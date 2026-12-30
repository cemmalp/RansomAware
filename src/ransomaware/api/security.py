"""API erişim kuralları. Tümü istek gövdesi okunmadan önce uygulanır.

FastAPI, yüklenen dosyayı uç nokta ve ``Depends`` denetimlerinden önce geçici dosyaya yazar.
Anahtar, oturum ve boyut denetimi orada kalsaydı, giriş yapmamış biri diski doldurabilirdi.
"""

from __future__ import annotations

import asyncio
import secrets
from collections.abc import Callable

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from pydantic import SecretStr
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ransomaware.accounts import Session

# 10.0.2.2, Android emülatörünün üzerinde çalıştığı bilgisayara verdiği addır. Sunucu yine yalnızca
# bu bilgisayarı dinler; sayı biçimindeki adres DNS ile taklit edilemez.
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]", "10.0.2.2"})

# Giriş yapmadan ulaşılabilen uçlar; gövdeleri de küçük tutulur.
_OPEN_PATHS = frozenset({"/v1/health", "/v1/login", "/v1/register"})
_OPEN_MAX_BODY = 8 * 1024
# Dosya yalnızca buraya yüklenir. Diğer uçların gövdesi belleğe alınır, bu yüzden sınırı küçüktür;
# en büyük geçmiş kaydı yine sığar.
_UPLOAD_PATH = "/v1/analyze"
_JSON_MAX_BODY = 16 * 1024 * 1024

_TOO_LARGE = "Dosya boyut sınırını aşıyor."
# Reddedilen isteğin kalanı bu süre boyunca okunup atılır; yoksa bağlantı kopar ve istemci
# hatanın nedenini göremez.
_DRAIN_S = 30.0


class Gatekeeper:
    """Tarayıcı, ``Host``, API anahtarı, boyut ve oturum denetimini yapan ASGI katmanı."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        api_key: SecretStr | None,
        local_only: bool,
        session: Callable[[str], Session | None],
        max_upload: int,
    ) -> None:
        self._app = app
        self._key = api_key
        self._local_only = local_only
        self._session = session
        self._max_upload = max_upload

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        is_open = scope["path"] in _OPEN_PATHS
        max_body = self._body_limit(scope["path"])
        refusal = self._refusal(headers, max_body)
        if refusal is not None:
            await _refuse(*refusal, scope, receive, send)
            return
        if not is_open:
            scheme, _, token = headers.get("authorization", "").partition(" ")
            valid = scheme.lower() == "bearer" and token
            session = await run_in_threadpool(self._session, token) if valid else None
            if session is None:
                # Bu başlık, uygulamanın oturum hatasını API anahtarı hatasından ayırmasını sağlar.
                extra = {"WWW-Authenticate": "Bearer"}
                await _refuse(401, "Giriş yapmanız gerekiyor.", scope, receive, send, extra)
                return
            scope.setdefault("state", {})["session"] = session
        await self._app(scope, _limited(receive, max_body), send)

    def _body_limit(self, path: str) -> int:
        if path in _OPEN_PATHS:
            return _OPEN_MAX_BODY
        return self._max_upload if path == _UPLOAD_PATH else _JSON_MAX_BODY

    def _refusal(self, headers: Headers, max_body: int) -> tuple[int, str] | None:
        if "origin" in headers:
            return 403, "Tarayıcıdan gelen istekler kabul edilmez."
        if self._local_only and _host_name(headers.get("host", "")) not in LOCAL_HOSTS:
            return 403, "Bu sunucu yalnızca yerel bağlantı kabul eder."
        if self._key is not None and not _same_key(headers.get("x-api-key"), self._key):
            return 401, "Geçersiz veya eksik API anahtarı."
        declared = headers.get("content-length", "")
        if declared.isdigit() and int(declared) > max_body:
            return 413, _TOO_LARGE
        return None


def _limited(receive: Receive, max_body: int) -> Receive:
    """Boyutunu bildirmeyen (chunked) istekleri de sınırda keser."""
    total = 0

    async def limited() -> Message:
        nonlocal total
        message = await receive()
        total += len(message.get("body", b""))
        if total > max_body:
            raise HTTPException(413, _TOO_LARGE)
        return message

    return limited


async def _refuse(
    status: int,
    detail: str,
    scope: Scope,
    receive: Receive,
    send: Send,
    headers: dict[str, str] | None = None,
) -> None:
    await _drain(receive)
    await JSONResponse({"detail": detail}, status, headers)(scope, receive, send)


def _same_key(given: str | None, expected: SecretStr) -> bool:
    return given is not None and secrets.compare_digest(
        given.encode(), expected.get_secret_value().encode()
    )


async def _drain(receive: Receive) -> None:
    try:
        async with asyncio.timeout(_DRAIN_S):
            while (await receive()).get("more_body", False):
                pass
    except TimeoutError:
        return


def _host_name(host: str) -> str:
    """``Host`` başlığından portu atar: ``127.0.0.1:8000`` -> ``127.0.0.1``."""
    host = host.strip().lower()
    if host.startswith("["):
        return host.split("]", 1)[0] + "]"
    return host.rsplit(":", 1)[0]
