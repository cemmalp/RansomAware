"""FastAPI uygulaması: yalnızca uç noktalar. İşin kendisi ``analysis`` ve ``chat`` içindedir."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, FastAPI, File, HTTPException, Path, Request, UploadFile

from ransomaware.api.analysis import AnalysisService, PipelineFactory
from ransomaware.api.chat import ChatFactory, ChatService
from ransomaware.api.schemas import (
    SHA256_PATTERN,
    AnalysisOut,
    ChatIn,
    ChatOut,
    HealthOut,
    ModeQuery,
)
from ransomaware.api.security import api_key_guard, origin_guard
from ransomaware.config import Settings
from ransomaware.domain import AnalysisMode

API_VERSION = "1"
# multipart sınırları ve form alanları için boyut payı
_MULTIPART_OVERHEAD = 64 * 1024


def create_app(
    settings: Settings,
    pipeline_factory: PipelineFactory | None = None,
    *,
    local_only: bool = True,
    chat_factory: ChatFactory | None = None,
) -> FastAPI:
    """``local_only=False`` yalnızca yerel ağa açılırken (API anahtarıyla) kullanılır."""
    analysis = AnalysisService(settings, pipeline_factory)
    chat_service = ChatService(settings, analysis.find_evidence, chat_factory)

    app = FastAPI(
        title="RansomAware API",
        version=API_VERSION,
        description="Dosyaları çalıştırmadan fidye yazılımı riskini değerlendirir.",
        dependencies=[Depends(api_key_guard(settings.api_key))],
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.middleware("http")(origin_guard(local_only=local_only))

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
        mode: ModeQuery = AnalysisMode.DUAL_AGENT,
    ) -> AnalysisOut:
        declared = request.headers.get("content-length")
        limit = settings.max_file_bytes + _MULTIPART_OVERHEAD
        if declared and declared.isdigit() and int(declared) > limit:
            raise HTTPException(413, "Dosya boyut sınırını aşıyor.")
        return analysis.analyze_upload(file.file, file.filename or "upload", mode)

    @app.get("/v1/hashes/{sha256}")
    def by_hash(
        sha256: Annotated[str, Path(pattern=SHA256_PATTERN)],
        mode: ModeQuery = AnalysisMode.MODEL_ONLY,
    ) -> AnalysisOut:
        return analysis.analyze_hash(sha256, mode)

    @app.post("/v1/chat")
    def chat(body: ChatIn) -> ChatOut:
        return chat_service.reply(body)

    return app
