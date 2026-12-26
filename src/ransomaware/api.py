"""Mobil uygulamanın kullandığı HTTP API.

Uç noktalar:
* ``GET  /v1/health``             : sunucu ve model durumu
* ``POST /v1/analyze``            : dosya yükle (multipart ``file``) ve analiz et
* ``GET  /v1/hashes/{sha256}``    : yalnızca özet değeriyle, daha önce incelenmiş dosyanın sonucu
* ``POST /v1/chat``               : taranmış bir dosya hakkında sohbet asistanına soru sor

Güvenlik ilkeleri:
* Yüklenen dosya **çalıştırılmaz**; karantinaya uzantısız ve salt okunur yazılır, analiz
  bitince silinir. Böylece klasör taramasında kişisel dosyalar sunucuda birikmez.
* URL ile analiz API'de bilinçli olarak yoktur: sunucunun istemci adına rastgele adreslere
  istek atması (SSRF) istenmez.
* Yanıtta sunucu üzerindeki dosya yolları ve dosyadan çıkarılan ham dizgiler yer almaz.
* ``RANSOMAWARE_API_KEY`` ayarlıysa her istekte ``X-API-Key`` başlığı gerekir.
* Tarayıcıdan gelen istekler (``Origin`` başlığı taşıyanlar) reddedilir: ziyaret edilen bir
  web sitesi kullanıcının tarayıcısı üzerinden yerel sunucuya dosya gönderip ücretli
  ayrıntılı taramayı başlatamaz. Uygulama tarayıcı olmadığı için bu başlığı göndermez.
* Yalnızca yerel dinlenirken ``Host`` başlığı da denetlenir (DNS rebinding'e karşı).
* Otomatik API belge sayfaları (``/docs``, ``/openapi.json``) kapalıdır.
* Sohbet için yalnızca son taranan dosyaların **kanıtı** (JSON) saklanır, dosyanın kendisi
  değil. Asistanın aracı yoktur; kararı değiştiremez, yalnızca açıklar. Konuşma ve soru
  uzunluğu sınırlıdır (ücretli API).
"""

from __future__ import annotations

import secrets
import tempfile
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path as FsPath
from typing import Annotated

import anthropic
from fastapi import Depends, FastAPI, File, Header, HTTPException, Path, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from ransomaware.agents.chat import ChatAgent, ChatTurn, Role, Verdict
from ransomaware.agents.llm import AgentError, LLMConfig, build_client
from ransomaware.config import Settings
from ransomaware.decision import risk_score
from ransomaware.details import technical_details
from ransomaware.domain import (
    AnalysisMode,
    AnalysisResult,
    Evidence,
    FindingSource,
    RiskLevel,
    Severity,
)
from ransomaware.ingest import SampleResolver, SourceError
from ransomaware.log import get_logger
from ransomaware.ml.dataset import EvidenceStore
from ransomaware.pipeline import AnalysisPipeline

log = get_logger(__name__)

API_VERSION = "1"
_SHA256 = r"^[0-9a-fA-F]{64}$"
# multipart sınırları ve form alanları için boyut payı
_MULTIPART_OVERHEAD = 64 * 1024

_MODE_QUERY = Query(description="model: yalnızca ML · single: Worker · dual: Worker+Supervisor")

_AGENTS_OFF = "Yapay zekâ ajanları sunucuda açık değil; sonuç model ve teknik inceleme ile verildi."

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]"})

PipelineFactory = Callable[[bool], AnalysisPipeline]
"""``with_agents`` alır, hazır bir analiz hattı döndürür."""

ChatFactory = Callable[[], ChatAgent]
_CHAT_FAILED = "Asistan şu an yanıt veremedi. Biraz sonra tekrar deneyin."
_CHAT_OFF = "Sohbet asistanı sunucuda açık değil (Claude API anahtarı ayarlı değil)."
# Kullanıcıya gösterilen açıklamanın ve asistan yanıtlarının en fazla uzunluğu
_MAX_SHOWN_TEXT = 8_000


# --------------------------------------------------------------------------- yanıt şemaları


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
    sha256: str = Field(pattern=_SHA256)
    risk_level: RiskLevel
    explanation: str = Field(max_length=_MAX_SHOWN_TEXT)
    messages: list[ChatMessageIn] = Field(min_length=1, max_length=60)


class ChatOut(BaseModel):
    answer: str
    remaining_questions: int


class HealthOut(BaseModel):
    status: str
    api_version: str
    model_loaded: bool
    auth_required: bool


# --------------------------------------------------------------------------- uygulama


def _host_name(host: str) -> str:
    """``Host`` başlığından portu atar: ``127.0.0.1:8000`` -> ``127.0.0.1``."""
    host = host.strip().lower()
    if host.startswith("["):
        return host.split("]", 1)[0] + "]"
    return host.rsplit(":", 1)[0]


def create_app(
    settings: Settings,
    pipeline_factory: PipelineFactory | None = None,
    *,
    local_only: bool = True,
    chat_factory: ChatFactory | None = None,
) -> FastAPI:
    """``local_only=False`` yalnızca yerel ağa açılırken (API anahtarıyla) kullanılır."""
    factory = pipeline_factory or (
        lambda with_agents: AnalysisPipeline.from_settings(settings, with_agents=with_agents)
    )
    pipelines: dict[bool, AnalysisPipeline] = {}
    evidence_store = EvidenceStore(settings.evidence_dir)
    recent_store = EvidenceStore(settings.recent_evidence_dir)
    chat_agents: list[ChatAgent] = []

    def default_chat() -> ChatAgent:
        cfg = LLMConfig(
            model=settings.chat_model,
            effort=settings.chat_effort,
            max_tokens=settings.chat_max_tokens,
            use_fallbacks=settings.use_refusal_fallbacks,
        )
        return ChatAgent(build_client(), cfg)

    def chat_agent() -> ChatAgent:
        if not chat_agents:
            try:
                chat_agents.append((chat_factory or default_chat)())
            except anthropic.AnthropicError as exc:
                log.warning("Sohbet asistanı kurulamadı: %s", exc)
                raise HTTPException(503, _CHAT_OFF) from exc
        return chat_agents[0]

    def remember(evidence: Evidence) -> None:
        """Sohbet için kanıtı saklar; saklanamaması analiz sonucunu bozmaz."""
        try:
            recent_store.put(evidence)
            files = sorted(
                settings.recent_evidence_dir.glob("*.json"), key=lambda f: f.stat().st_mtime
            )
            for old in files[: max(0, len(files) - settings.recent_evidence_limit)]:
                old.unlink(missing_ok=True)
        except OSError as exc:
            log.warning("Sohbet kanıtı saklanamadı: %s", type(exc).__name__)

    def pipeline_for(mode: AnalysisMode) -> tuple[AnalysisPipeline, AnalysisMode, list[str]]:
        """Ajanlar kullanılamıyorsa ayrıntılı tarama model ve teknik incelemeyle sürer."""
        with_agents = mode is not AnalysisMode.MODEL_ONLY
        if with_agents not in pipelines:
            try:
                pipelines[with_agents] = factory(with_agents)
            except anthropic.AnthropicError as exc:
                log.warning("Ajanlı analiz hattı kurulamadı: %s", exc)
                pipeline, fallback, _ = pipeline_for(AnalysisMode.MODEL_ONLY)
                return pipeline, fallback, [_AGENTS_OFF]
        return pipelines[with_agents], mode, []

    def respond(result: AnalysisResult, requested: AnalysisMode, notes: list[str]) -> AnalysisOut:
        detailed = requested is not AnalysisMode.MODEL_ONLY
        return AnalysisOut.from_result(result, detailed=detailed, extra_notes=notes)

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
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.middleware("http")
    async def reject_browsers_and_foreign_hosts(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if "origin" in request.headers:
            return JSONResponse({"detail": "Tarayıcıdan gelen istekler kabul edilmez."}, 403)
        if local_only and _host_name(request.headers.get("host", "")) not in LOCAL_HOSTS:
            return JSONResponse({"detail": "Bu sunucu yalnızca yerel bağlantı kabul eder."}, 403)
        return await call_next(request)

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
        pipeline, effective, notes = pipeline_for(mode)
        settings.quarantine_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            dir=settings.quarantine_dir, prefix="upload-", ignore_cleanup_errors=True
        ) as tmp:
            resolver = SampleResolver(FsPath(tmp), max_bytes=settings.max_file_bytes)
            try:
                sample = resolver.from_stream(
                    file.file, display_name=file.filename or "upload", origin="api-upload"
                )
            except SourceError as exc:
                raise HTTPException(413, str(exc)) from exc
            result = pipeline.decide(pipeline.collect_evidence_for(sample), effective)
        remember(result.evidence)
        return respond(result, mode, notes)

    @app.get("/v1/hashes/{sha256}")
    def by_hash(
        sha256: Annotated[str, Path(pattern=_SHA256)],
        mode: Annotated[AnalysisMode, _MODE_QUERY] = AnalysisMode.MODEL_ONLY,
    ) -> AnalysisOut:
        evidence = evidence_store.get(sha256.lower())
        if evidence is None:
            # Kayıt yokluğu "güvenli" anlamına gelmez; istemci dosyayı yüklemelidir.
            raise HTTPException(404, "Bu özet değeri için kayıt yok; dosyayı yükleyerek inceleyin.")
        pipeline, effective, notes = pipeline_for(mode)
        result = pipeline.decide(pipeline.with_prediction(evidence), effective)
        return respond(result, mode, notes)

    @app.post("/v1/chat")
    def chat(body: ChatIn) -> ChatOut:
        if body.messages[-1].role != "user":
            raise HTTPException(422, "Son mesaj kullanıcıdan gelmeli.")
        asked = sum(m.role == "user" for m in body.messages)
        if asked > settings.chat_max_user_messages:
            raise HTTPException(
                429, f"Bu dosya için en fazla {settings.chat_max_user_messages} soru sorulabilir."
            )
        if any(
            m.role == "user" and len(m.content) > settings.chat_max_message_chars
            for m in body.messages
        ):
            raise HTTPException(
                422, f"Soru en fazla {settings.chat_max_message_chars} karakter olabilir."
            )
        sha = body.sha256.lower()
        evidence = recent_store.get(sha) or evidence_store.get(sha)
        if evidence is None:
            raise HTTPException(404, "Bu dosyanın kaydı yok; sormak için dosyayı yeniden tarayın.")
        agent = chat_agent()
        history = [ChatTurn(m.role, m.content) for m in body.messages]
        verdict = Verdict(
            body.risk_level, body.explanation, score=risk_score(body.risk_level, evidence)
        )
        try:
            answer = agent.reply(evidence, verdict, history)
        except AgentError as exc:
            log.warning("Sohbet yanıtı alınamadı: %s", exc)
            raise HTTPException(502, _CHAT_FAILED) from exc
        return ChatOut(answer=answer, remaining_questions=settings.chat_max_user_messages - asked)

    return app
