"""API istek ve yanıt şemaları."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import Query
from pydantic import BaseModel, Field, SecretStr

from ransomaware.accounts import HistoryKind
from ransomaware.agents.chat import Role
from ransomaware.decision import risk_score
from ransomaware.details import technical_details
from ransomaware.domain import (
    AnalysisMode,
    AnalysisResult,
    FindingSource,
    RiskLevel,
    Severity,
)
from ransomaware.links.checker import MachineState
from ransomaware.links.protocol import MAX_URL

SHA256_PATTERN = r"^[0-9a-fA-F]{64}$"
# Kullanıcıya gösterilen açıklamanın ve asistan yanıtlarının en fazla uzunluğu
_MAX_SHOWN_TEXT = 8_000

ModeQuery = Annotated[
    AnalysisMode,
    Query(description="model: yalnızca ML · single: Worker · dual: Worker+Supervisor"),
]


class FindingOut(BaseModel):
    id: str
    source: FindingSource
    severity: Severity
    description: str


class DetailOut(BaseModel):
    label: str
    value: str


class AnalysisOut(BaseModel):
    sha256: str
    file_name: str
    size: int
    risk_level: RiskLevel
    risk_label: str
    risk_score: int
    explanation: str
    model_probability: float | None
    findings: list[FindingOut]
    details: list[DetailOut]
    notes: list[str]
    mode: AnalysisMode
    rounds: int
    duration_s: float
    analyzed_at: datetime

    @classmethod
    def from_result(
        cls, r: AnalysisResult, *, detailed: bool, extra_notes: list[str]
    ) -> AnalysisOut:
        e = r.evidence
        return cls(
            sha256=e.sample.sha256,
            file_name=e.sample.display_name,
            size=e.sample.size,
            risk_level=r.risk_level,
            risk_label=r.risk_level.label_tr,
            risk_score=risk_score(r.risk_level, e),
            explanation=r.explanation,
            model_probability=e.prediction.probability if e.prediction else None,
            findings=[
                FindingOut(id=f.id, source=f.source, severity=f.severity, description=f.description)
                for f in e.findings
            ],
            details=[DetailOut(label=k, value=v) for k, v in technical_details(e)]
            if detailed
            else [],
            notes=[*r.notes, *extra_notes],
            mode=r.mode,
            rounds=r.rounds,
            duration_s=r.duration_s,
            analyzed_at=r.analyzed_at,
        )


class ChatMessageIn(BaseModel):
    role: Role
    content: str = Field(min_length=1, max_length=_MAX_SHOWN_TEXT)


class ChatIn(BaseModel):
    sha256: str = Field(pattern=SHA256_PATTERN)
    risk_level: RiskLevel
    explanation: str = Field(max_length=_MAX_SHOWN_TEXT)
    messages: list[ChatMessageIn] = Field(min_length=1, max_length=60)


class ChatOut(BaseModel):
    answer: str
    remaining_questions: int


class DownloadGuardIn(BaseModel):
    enabled: bool


class DownloadGuardOut(BaseModel):
    available: bool
    enabled: bool


class LinkIn(BaseModel):
    url: str = Field(min_length=1, max_length=MAX_URL)
    mode: AnalysisMode = AnalysisMode.MODEL_ONLY


class LinkStatusOut(BaseModel):
    available: bool
    state: MachineState


class LinkOut(BaseModel):
    """``analysis`` boşsa bağlantı bir dosya değil, web sayfası açıyordur."""

    host: str
    final_host: str
    warnings: list[str]
    analysis: AnalysisOut | None


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(min_length=1, max_length=200)


class PasswordIn(BaseModel):
    current_password: SecretStr = Field(min_length=1, max_length=200)
    new_password: SecretStr = Field(min_length=1, max_length=200)


class LoginOut(BaseModel):
    token: str
    username: str


class HistoryIn(BaseModel):
    # İndirme kayıtlarını yalnızca sunucu yazar.
    kind: Literal["scan", "folder"]
    record: dict[str, Any]


class HistoryItemOut(BaseModel):
    id: int
    kind: HistoryKind
    created_at: datetime
    record: dict[str, Any]


class HealthOut(BaseModel):
    status: str
    api_version: str
    model_loaded: bool
    auth_required: bool
