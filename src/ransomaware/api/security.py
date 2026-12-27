"""API erişim kuralları. Tümü istek gövdesi okunmadan önce uygulanır.

FastAPI, yüklenen dosyayı uç nokta ve ``Depends`` denetimlerinden önce geçici dosyaya yazar.
Anahtar ve boyut denetimi orada kalsaydı, anahtarı olmayan biri diski doldurabilirdi.
"""

from __future__ import annotations

import asyncio
import secrets

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from pydantic import SecretStr
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]"})

_TOO_LARGE = "Dosya boyut sınırını aşıyor."
# Reddedilen isteğin kalanı bu süre boyunca okunup atılır; yoksa bağlantı kopar ve istemci
# hatanın nedenini göremez.
_DRAIN_S = 30.0


class Gatekeeper:
    """Tarayıcı, ``Host``, API anahtarı ve boyut denetimini yapan ASGI katmanı."""

    def __init__(
        self, app: ASGIApp, *, api_key: SecretStr | None, local_only: bool, max_body: int
    ) -> None:
        self._app = app
        self._key = api_key
        self._local_only = local_only
        self._max_body = max_body

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        refusal = self._refusal(Headers(scope=scope))
        if refusal is not None:
            status, detail = refusal
            await _drain(receive)
            await JSONResponse({"detail": detail}, status)(scope, receive, send)
            return
        await self._app(scope, self._limited(receive), send)

    def _refusal(self, headers: Headers) -> tuple[int, str] | None:
        if "origin" in headers:
            return 403, "Tarayıcıdan gelen istekler kabul edilmez."
        if self._local_only and _host_name(headers.get("host", "")) not in LOCAL_HOSTS:
            return 403, "Bu sunucu yalnızca yerel bağlantı kabul eder."
        if self._key is not None and not _same_key(headers.get("x-api-key"), self._key):
            return 401, "Geçersiz veya eksik API anahtarı."
        declared = headers.get("content-length", "")
        if declared.isdigit() and int(declared) > self._max_body:
            return 413, _TOO_LARGE
        return None

    def _limited(self, receive: Receive) -> Receive:
        """Boyutunu bildirmeyen (chunked) istekleri de sınırda keser."""
        total = 0

        async def limited() -> Message:
            nonlocal total
            message = await receive()
            total += len(message.get("body", b""))
            if total > self._max_body:
                raise HTTPException(413, _TOO_LARGE)
            return message

        return limited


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
