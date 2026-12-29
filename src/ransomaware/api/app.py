"""FastAPI uygulaması: yalnızca uç noktalar. İşin kendisi ``analysis`` ve ``chat`` içindedir."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI, File, Path, Query, UploadFile
from starlette.concurrency import run_in_threadpool

from ransomaware.accounts import AccountStore, HistoryKind
from ransomaware.api.accounts import AccountService, CurrentSession
from ransomaware.api.analysis import AnalysisService, PipelineFactory
from ransomaware.api.chat import ChatFactory, ChatService
from ransomaware.api.downloads import DownloadGuard
from ransomaware.api.links import LinkService
from ransomaware.api.schemas import (
    SHA256_PATTERN,
    AnalysisOut,
    ChatIn,
    ChatOut,
    DownloadGuardIn,
    DownloadGuardOut,
    HealthOut,
    HistoryIn,
    HistoryItemOut,
    LinkIn,
    LinkOut,
    LinkStatusOut,
    LoginIn,
    LoginOut,
    ModeQuery,
    PasswordIn,
)
from ransomaware.api.security import Gatekeeper
from ransomaware.config import Settings
from ransomaware.domain import AnalysisMode
from ransomaware.links.checker import LinkChecker
from ransomaware.links.machine import VirtualBoxMachine

API_VERSION = "1"

HistoryKinds = Annotated[list[HistoryKind], Query(alias="kind", min_length=1)]
# multipart sınırları ve form alanları için boyut payı
_MULTIPART_OVERHEAD = 64 * 1024


def create_app(
    settings: Settings,
    pipeline_factory: PipelineFactory | None = None,
    *,
    local_only: bool = True,
    chat_factory: ChatFactory | None = None,
    download_guard: DownloadGuard | None = None,
    link_checker: LinkChecker | None = None,
) -> FastAPI:
    """``local_only=False`` yalnızca yerel ağa açılırken (API anahtarıyla) kullanılır."""
    analysis = AnalysisService(settings, pipeline_factory)
    chat_service = ChatService(settings, analysis.find_evidence, chat_factory)
    store = AccountStore(settings.accounts_db, allow_demo=local_only)
    accounts = AccountService(store)
    guard = download_guard or DownloadGuard(analysis.local_pipeline, store, allowed=local_only)

    checker = link_checker or LinkChecker(VirtualBoxMachine(settings))
    links = LinkService(checker, analysis)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await run_in_threadpool(checker.close)

    app = FastAPI(
        title="RansomAware API",
        version=API_VERSION,
        description="Dosyaları çalıştırmadan fidye yazılımı riskini değerlendirir.",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.add_middleware(
        Gatekeeper,
        api_key=settings.api_key,
        local_only=local_only,
        session=store.session,
        max_body=settings.max_file_bytes + _MULTIPART_OVERHEAD,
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
        file: Annotated[UploadFile, File(description="İncelenecek dosya; çalıştırılmaz")],
        mode: ModeQuery = AnalysisMode.DUAL_AGENT,
    ) -> AnalysisOut:
        return analysis.analyze_upload(file.file, file.filename or "upload", mode)

    @app.get("/v1/hashes/{sha256}")
    def by_hash(
        sha256: Annotated[str, Path(pattern=SHA256_PATTERN)],
        mode: ModeQuery = AnalysisMode.MODEL_ONLY,
    ) -> AnalysisOut:
        return analysis.analyze_hash(sha256, mode)

    @app.get("/v1/links")
    def link_status() -> LinkStatusOut:
        return links.status()

    @app.post("/v1/links/prepare")
    def prepare_links() -> LinkStatusOut:
        return links.prepare()

    @app.post("/v1/links")
    def check_link(body: LinkIn) -> LinkOut:
        return links.check(body)

    @app.post("/v1/chat")
    def chat(body: ChatIn) -> ChatOut:
        return chat_service.reply(body)

    @app.get("/v1/downloads")
    def downloads() -> DownloadGuardOut:
        return guard.status()

    @app.post("/v1/downloads")
    def switch_downloads(body: DownloadGuardIn, session: CurrentSession) -> DownloadGuardOut:
        return guard.switch(body.enabled, session)

    @app.post("/v1/login")
    def login(body: LoginIn) -> LoginOut:
        return accounts.login(body)

    @app.post("/v1/register", status_code=201)
    def register(body: LoginIn) -> LoginOut:
        return accounts.register(body)

    @app.post("/v1/password", status_code=204)
    def change_password(body: PasswordIn, session: CurrentSession) -> None:
        accounts.change_password(session, body)
        guard.password_changed(session)

    @app.post("/v1/logout", status_code=204)
    def logout(session: CurrentSession) -> None:
        guard.session_closed(session)
        store.logout(session)

    @app.get("/v1/history")
    def history(session: CurrentSession, kinds: HistoryKinds) -> list[HistoryItemOut]:
        return accounts.history(session, kinds)

    @app.post("/v1/history", status_code=201)
    def add_history(body: HistoryIn, session: CurrentSession) -> dict[str, int]:
        return {"id": accounts.add(session, body)}

    @app.delete("/v1/history", status_code=204)
    def clear_history(session: CurrentSession, kinds: HistoryKinds) -> None:
        accounts.clear(session, kinds)

    @app.delete("/v1/history/{item_id}", status_code=204)
    def remove_history(item_id: int, session: CurrentSession) -> None:
        accounts.remove(session, item_id)

    return app
