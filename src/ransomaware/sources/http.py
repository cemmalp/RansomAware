"""Dış servisler için küçük HTTP katmanı (standart kütüphane).

Testlerde ağ kullanılmaması için istemciler ``Transport`` alır; varsayılanı ``urlopen``'dır.
"""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any
from urllib.parse import urlencode

USER_AGENT = "RansomAware/0.1 (research)"

Transport = Callable[[urllib.request.Request, float], bytes]


class SourceAPIError(RuntimeError):
    """Dış servis hatası. ``status``: HTTP hatasıysa durum kodu."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def urlopen_transport(request: urllib.request.Request, timeout: float) -> bytes:
    if not request.full_url.startswith("https://"):
        raise SourceAPIError("Yalnızca HTTPS uç noktalarına istek yapılır.")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:  # noqa: S310 - https doğrulandı
            body: bytes = resp.read()
            return body
    except urllib.error.HTTPError as exc:
        raise SourceAPIError(f"HTTP {exc.code}: {request.full_url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise SourceAPIError(f"Ağ hatası: {exc.reason}") from exc
    except (TimeoutError, OSError, http.client.HTTPException) as exc:
        # Yanıt okunurken zaman aşımı / bağlantı kopması URLError'a sarılmaz.
        raise SourceAPIError(f"Ağ hatası: {type(exc).__name__}: {exc}") from exc


def build_request(
    url: str,
    *,
    headers: dict[str, str],
    form: dict[str, str] | None = None,
) -> urllib.request.Request:
    data = urlencode(form).encode() if form is not None else None
    return urllib.request.Request(  # noqa: S310 - şema transport'ta doğrulanır
        url,
        data=data,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json", **headers},
        method="POST" if data is not None else "GET",
    )


def parse_json(body: bytes, what: str) -> Any:
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise SourceAPIError(f"{what}: geçersiz JSON yanıtı") from exc
