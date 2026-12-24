"""Alan modelleri.

Bu modeller analiz hattının her aşamasında taşınır, JSON olarak saklanır ve
yapay zekâ ajanlarına kanıt olarak sunulur. Hepsi değiştirilemez (frozen) tutulur.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# --------------------------------------------------------------------------- enumlar


class RiskLevel(StrEnum):
    SAFE = "guvenli"
    SUSPICIOUS = "supheli"
    HIGH_RISK = "yuksek_risk"
    UNCERTAIN = "belirsiz"

    @property
    def label_tr(self) -> str:
        return _RISK_LABELS[self]

    @property
    def is_positive(self) -> bool:
        """Deneylerde ikili etiket: belirsiz sonuçlar temkinli olarak pozitif sayılır."""
        return self is not RiskLevel.SAFE


_RISK_LABELS = {
    RiskLevel.SAFE: "Güvenli",
    RiskLevel.SUSPICIOUS: "Şüpheli",
    RiskLevel.HIGH_RISK: "Yüksek Risk",
    RiskLevel.UNCERTAIN: "Belirsiz",
}


class Severity(StrEnum):
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


FindingSource = Literal["static", "dynamic", "model"]


class AnalysisMode(StrEnum):
    MODEL_ONLY = "model"
    SINGLE_AGENT = "single"
    DUAL_AGENT = "dual"


# --------------------------------------------------------------------------- girdiler


class SampleFile(_Frozen):
    """İncelenen dosya. ``origin`` kullanıcının verdiği yol veya URL'dir."""

    path: Path
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size: int = Field(ge=0)
    origin: str
    display_name: str


class Finding(_Frozen):
    """Tek bir teknik bulgu. ``id`` ajanların gerekçelerinde atıf için kullanılır."""

    id: str
    source: FindingSource
    category: str
    severity: Severity
    description: str
    evidence: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- statik


class SectionInfo(_Frozen):
    name: str
    entropy: float
    raw_size: int
    virtual_size: int
    executable: bool
    writable: bool


class FormatCategory(StrEnum):
    PASSIVE = "passive"
    DOCUMENT = "document"
    SCRIPT = "script"
    ARCHIVE = "archive"
    UNKNOWN = "unknown"


class FileFormat(_Frozen):
    """PE olmayan dosyanın türü. ``inspected``: etkin içerik denetimi eksiksiz yapılabildi."""

    label: str
    category: FormatCategory
    inspected: bool = False


class StaticReport(_Frozen):
    sha256: str
    size: int
    entropy: float
    is_pe: bool
    parse_error: str | None = None
    file_format: FileFormat | None = None
    is_dll: bool = False
    is_64bit: bool = False
    compile_timestamp: int | None = None
    sections: list[SectionInfo] = Field(default_factory=list)
    imports: list[str] = Field(default_factory=list, description="'dll!fonksiyon' biçiminde")
    imphash: str | None = None
    tlsh: str | None = None
    has_signature: bool = False
    has_overlay: bool = False
    indicator_counts: dict[str, int] = Field(default_factory=dict)
    indicator_matches: dict[str, list[str]] = Field(default_factory=dict)
    # Artık doldurulmuyor; kayıtlı kanıt dosyaları bu alanı içerdiği için şemada duruyor.
    yara_matches: list[str] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)


# --------------------------------------------------------------------------- dinamik


class DynamicReport(_Frozen):
    """İzole sandbox ortamında üretilmiş davranış raporunun normalize edilmiş hâli."""

    sha256: str
    source: str
    files_written: int = 0
    files_renamed: int = 0
    files_deleted: int = 0
    distinct_extensions_written: int = 0
    ransom_note_drops: int = 0
    recovery_inhibition_commands: int = 0
    processes: list[str] = Field(default_factory=list)
    commands: list[str] = Field(default_factory=list)
    registry_writes: int = 0
    network_hosts: list[str] = Field(default_factory=list)
    signatures: list[str] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)


# --------------------------------------------------------------------------- model


class FeatureContribution(_Frozen):
    """Bir özelliğin model olasılığına SHAP katkısı (olasılık biriminde, işaretli)."""

    feature: str
    value: float
    impact: float


class ModelPrediction(_Frozen):
    probability: float = Field(ge=0.0, le=1.0)
    threshold: float = Field(ge=0.0, le=1.0)
    model_name: str
    # Modelin ortalama (taban) olasılığı; taban + katkıların toplamı = probability.
    base_value: float | None = None
    # Etkisi en büyük özellikler, büyükten küçüğe. Açıklanamayan modelde boş.
    contributions: list[FeatureContribution] = Field(default_factory=list)

    @property
    def label(self) -> int:
        return int(self.probability >= self.threshold)


class ArchiveReport(_Frozen):
    """Arşivdeki dosyaların toplu sonucu. ``complete``: hepsi incelenebildi."""

    file_count: int
    inspected_count: int
    encrypted: bool
    complete: bool
    worst: RiskLevel
    risky_count: int = 0
    risky_names: list[str] = Field(default_factory=list)


class Evidence(_Frozen):
    """Ajanlara sunulan ve deneylerde yeniden kullanılan tüm kanıt paketi."""

    sample: SampleFile
    static: StaticReport
    dynamic: DynamicReport | None = None
    prediction: ModelPrediction | None = None
    archive: ArchiveReport | None = None

    @property
    def findings(self) -> list[Finding]:
        dyn = self.dynamic.findings if self.dynamic else []
        return [*self._archive_findings(), *self.static.findings, *dyn]

    def _archive_findings(self) -> list[Finding]:
        a = self.archive
        if a is None or not a.risky_count:
            return []
        high = a.worst is RiskLevel.HIGH_RISK
        more = a.risky_count - len(a.risky_names)
        names = ", ".join(a.risky_names) + (f" ve {more} dosya daha" if more else "")
        return [
            Finding(
                id="S-archived_risk",
                source="static",
                category="archived_risk",
                severity=Severity.HIGH if high else Severity.MEDIUM,
                description=f"Arşivin içinde riskli dosya var: {names}",
            )
        ]


# --------------------------------------------------------------------------- ajan çıktıları


class WorkerAssessment(_Frozen):
    risk_level: RiskLevel
    confidence: float = Field(ge=0.0, le=1.0)
    summary: str
    key_finding_ids: list[str]
    reasoning: str


class SupervisorReview(_Frozen):
    approved: bool
    risk_level: RiskLevel
    needs_more_investigation: bool
    issues: list[str]
    feedback_for_worker: str
    user_explanation: str


# --------------------------------------------------------------------------- sonuç


class AnalysisResult(_Frozen):
    evidence: Evidence
    mode: AnalysisMode
    risk_level: RiskLevel
    explanation: str
    worker: WorkerAssessment | None = None
    supervisor: SupervisorReview | None = None
    rounds: int = 0
    notes: list[str] = Field(default_factory=list)
    duration_s: float = 0.0
    analyzed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
