"""Mobil uygulamanın kullandığı HTTP API.

Uç noktalar:
* ``GET  /v1/health``             : sunucu ve model durumu
* ``POST /v1/analyze``            : dosya yükle (multipart ``file``) ve analiz et
* ``GET  /v1/hashes/{sha256}``    : yalnızca özet değeriyle, daha önce incelenmiş dosyanın sonucu

Güvenlik ilkeleri:
* Yüklenen dosya **çalıştırılmaz**; karantinaya uzantısız ve salt okunur yazılır.
* URL ile analiz API'de bilinçli olarak yoktur: sunucunun istemci adına rastgele adreslere
  istek atması (SSRF) istenmez.
* Yanıtta sunucu üzerindeki dosya yolları ve dosyadan çıkarılan ham dizgiler yer almaz.
* ``RANSOMAWARE_API_KEY`` ayarlıysa her istekte ``X-API-Key`` başlığı gerekir.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable
from datetime import datetime
from typing import Annotated

import anthropic
from fastapi import Depends, FastAPI, File, Header, HTTPException, Path, Query, Request, UploadFile
from pydantic import BaseModel

from ransomaware.config import Settings
from ransomaware.domain import AnalysisMode, AnalysisResult, FindingSource, RiskLevel, Severity
from ransomaware.ingest import SourceError
from ransomaware.log import get_logger
from ransomaware.ml.dataset import EvidenceStore
from ransomaware.pipeline import AnalysisPipeline

log = get_logger(__name__)

API_VERSION = "1"
_SHA256 = r"^[0-9a-fA-F]{64}$"
# multipart sınırları ve form alanları için boyut payı
_MULTIPART_OVERHEAD = 64 * 1024

_MODE_QUERY = Query(description="model: yalnızca ML · single: Worker · dual: Worker+Supervisor")

PipelineFactory = Callable[[bool], AnalysisPipeline]
"""``with_agents`` alır, hazır bir analiz hattı döndürür."""


# --------------------------------------------------------------------------- yanıt şemaları


class FindingOut(BaseModel):
    id: str
    source: FindingSource
    severity: Severity
    description: str


class AnalysisOut(BaseModel):
    sha256: str
    file_name: str
    size: int
    risk_level: RiskLevel
    risk_label: str
    explanation: str
    model_probability: float | None
    findings: list[FindingOut]
    notes: list[str]
    mode: AnalysisMode
    rounds: int
    duration_s: float
    analyzed_at: datetime

    @classmethod
    def from_result(cls, r: AnalysisResult) -> AnalysisOut:
        e = r.evidence
        return cls(
            sha256=e.sample.sha256,
            file_name=e.sample.display_name,
            size=e.sample.size,
            risk_level=r.risk_level,
            risk_label=r.risk_level.label_tr,
            explanation=r.explanation,
            model_probability=e.prediction.probability if e.prediction else None,
            findings=[
                FindingOut(id=f.id, source=f.source, severity=f.severity, description=f.description)
                for f in e.findings
            ],
            notes=r.notes,
            mode=r.mode,
            rounds=r.rounds,
            duration_s=r.duration_s,
            analyzed_at=r.analyzed_at,
        )


class HealthOut(BaseModel):
    status: str
    api_version: str
    model_loaded: bool
    auth_required: bool


# --------------------------------------------------------------------------- uygulama


def create_app(settings: Settings, pipeline_factory: PipelineFactory | None = None) -> FastAPI:
    factory = pipeline_factory or (
        lambda with_agents: AnalysisPipeline.from_settings(settings, with_agents=with_agents)
    )
    pipelines: dict[bool, AnalysisPipeline] = {}
    evidence_store = EvidenceStore(settings.evidence_dir)

    def pipeline_for(mode: AnalysisMode) -> AnalysisPipeline:
        with_agents = mode is not AnalysisMode.MODEL_ONLY
        if with_agents not in pipelines:
            try:
                pipelines[with_agents] = factory(with_agents)
            except anthropic.AnthropicError as exc:
                log.warning("Ajanlı analiz hattı kurulamadı: %s", exc)
                raise HTTPException(
                    503, "Ajanlı analiz şu an kullanılamıyor; mode=model ile deneyin."
                ) from exc
        return pipelines[with_agents]

    def require_api_key(x_api_key: Annotated[str | None, Header()] = None) -> None:
        expected = settings.api_key
        if expected is None:
            return
        if x_api_key is None or not secrets.compare_digest(
            x_api_key.encode(), expected.get_secret_value().encode()
        ):
            raise HTTPException(401, "Geçersiz veya eksik API anahtarı.")

    app = FastAPI(
        title="RansomAware API",
        version=API_VERSION,
        description="Dosyaları çalıştırmadan fidye yazılımı riskini değerlendirir.",
        dependencies=[Depends(require_api_key)],
    )

    @app.get("/v1/health")
    def health() -> HealthOut:
        return HealthOut(
            status="ok",
            api_version=API_VERSION,
            model_loaded=settings.model_path.is_file(),
            auth_required=settings.api_key is not None,
        )

    @app.post("/v1/analyze")
    def analyze(
        request: Request,
        file: Annotated[UploadFile, File(description="İncelenecek dosya; çalıştırılmaz")],
        mode: Annotated[AnalysisMode, _MODE_QUERY] = AnalysisMode.DUAL_AGENT,
    ) -> AnalysisOut:
        declared = request.headers.get("content-length")
        limit = settings.max_file_bytes + _MULTIPART_OVERHEAD
        if declared and declared.isdigit() and int(declared) > limit:
            raise HTTPException(413, "Dosya boyut sınırını aşıyor.")
        pipeline = pipeline_for(mode)
        try:
            sample = pipeline.resolver.from_stream(
                file.file, display_name=file.filename or "upload", origin="api-upload"
            )
        except SourceError as exc:
            raise HTTPException(413, str(exc)) from exc
        result = pipeline.decide(pipeline.collect_evidence_for(sample), mode)
        return AnalysisOut.from_result(result)

    @app.get("/v1/hashes/{sha256}")
    def by_hash(
        sha256: Annotated[str, Path(pattern=_SHA256)],
        mode: Annotated[AnalysisMode, _MODE_QUERY] = AnalysisMode.MODEL_ONLY,
    ) -> AnalysisOut:
        evidence = evidence_store.get(sha256.lower())
        if evidence is None:
            # Kayıt yokluğu "güvenli" anlamına gelmez; istemci dosyayı yüklemelidir.
            raise HTTPException(404, "Bu özet değeri için kayıt yok; dosyayı yükleyerek inceleyin.")
        pipeline = pipeline_for(mode)
        result = pipeline.decide(pipeline.with_prediction(evidence), mode)
        return AnalysisOut.from_result(result)

    return app
