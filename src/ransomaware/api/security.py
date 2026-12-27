"""API erişim kuralları: anahtar, tarayıcı istekleri ve yerel bağlantı denetimi."""

from __future__ import annotations

import secrets
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import SecretStr

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]"})

Next = Callable[[Request], Awaitable[Response]]


def api_key_guard(expected: SecretStr | None) -> Callable[..., None]:
    def require_api_key(x_api_key: Annotated[str | None, Header()] = None) -> None:
        if expected is None:
            return
        if x_api_key is None or not secrets.compare_digest(
            x_api_key.encode(), expected.get_secret_value().encode()
        ):
            raise HTTPException(401, "Geçersiz veya eksik API anahtarı.")

    return require_api_key


def origin_guard(*, local_only: bool) -> Callable[[Request, Next], Awaitable[Response]]:
    async def reject_browsers_and_foreign_hosts(request: Request, call_next: Next) -> Response:
        if "origin" in request.headers:
            return JSONResponse({"detail": "Tarayıcıdan gelen istekler kabul edilmez."}, 403)
        if local_only and _host_name(request.headers.get("host", "")) not in LOCAL_HOSTS:
            return JSONResponse({"detail": "Bu sunucu yalnızca yerel bağlantı kabul eder."}, 403)
        return await call_next(request)

    return reject_browsers_and_foreign_hosts


def _host_name(host: str) -> str:
    """``Host`` başlığından portu atar: ``127.0.0.1:8000`` -> ``127.0.0.1``."""
    host = host.strip().lower()
    if host.startswith("["):
        return host.split("]", 1)[0] + "]"
    return host.rsplit(":", 1)[0]
