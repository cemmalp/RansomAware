"""Bağlantıdaki dosyayı indirir (yalnızca sanal makinede kullanılır).

Yalnızca internetteki adreslere bağlanır: bir bağlantı ya da yönlendirme, ev ağındaki modeme
veya bu makinenin kendi servislerine ulaşamaz. Denetim, bağlanılan gerçek adrese bakar; bu
yüzden site adının sonradan başka adrese çevrilmesi de onu aşamaz.
"""

from __future__ import annotations

import ipaddress
import socket
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass
from email.message import Message
from http.client import HTTPConnection, HTTPException, HTTPResponse, HTTPSConnection
from typing import IO, Any, cast
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit
from urllib.request import (
    HTTPHandler,
    HTTPRedirectHandler,
    HTTPSHandler,
    OpenerDirector,
    ProxyHandler,
    Request,
    build_opener,
)

from ransomaware.domain import SampleFile
from ransomaware.ingest import SampleResolver, SourceError
from ransomaware.links.protocol import LinkError, normalize_url

# Bazı siteler tanımadığı istemciye dosya yerine hata sayfası verir.
_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) RansomAware"

AddressCheck = Callable[[str], bool]


@dataclass(frozen=True)
class Fetched:
    sample: SampleFile
    host: str
    final_host: str
    encrypted: bool
    declared_page: bool
    """Sunucu yanıtı indirilecek dosya olarak değil, web sayfası olarak gönderdi."""


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def fetch(
    url: str,
    resolver: SampleResolver,
    *,
    timeout_s: float = 30.0,
    total_s: float = 180.0,
    allowed: AddressCheck = is_public,
) -> Fetched:
    url = normalize_url(url)
    hops = _Redirects()
    opener = _opener(hops, allowed)
    try:
        with opener.open(Request(url, headers={"User-Agent": _USER_AGENT}), timeout=timeout_s) as r:  # noqa: S310 - şema normalize_url içinde denetlendi
            headers: Message = r.headers
            final_url: str = r.geturl()
            sample = resolver.from_stream(
                cast(Any, _Timed(r, total_s)),
                display_name=_file_name(headers, final_url),
                origin="link",
            )
    except HTTPError as exc:
        raise LinkError(f"Site dosyayı vermedi (hata {exc.code}).") from exc
    except SourceError as exc:
        raise LinkError(str(exc)) from exc
    except URLError as exc:
        if isinstance(exc.reason, LinkError):
            raise exc.reason from exc
        raise LinkError(_reason(exc.reason)) from exc
    except (OSError, HTTPException, ValueError) as exc:
        if isinstance(exc, LinkError):
            raise
        raise LinkError(_reason(exc)) from exc
    declared_size = headers.get("Content-Length", "")
    if declared_size.isdigit() and sample.size < int(declared_size):
        raise LinkError("Dosya yarıda kesildi; yeniden deneyin.")
    return Fetched(
        sample=sample,
        host=urlsplit(url).hostname or "",
        final_host=urlsplit(final_url).hostname or "",
        encrypted=all(u.startswith("https://") for u in (url, *hops.urls)),
        declared_page=(
            headers.get_content_type() in {"text/html", "application/xhtml+xml"}
            and headers.get_content_disposition() != "attachment"
        ),
    )


# --------------------------------------------------------------------------- bağlantı


def _opener(hops: _Redirects, allowed: AddressCheck) -> OpenerDirector:
    def check(sock: socket.socket) -> None:
        if not allowed(str(sock.getpeername()[0])):
            sock.close()
            raise LinkError("Bağlantı internetteki bir siteye değil, yerel ağa gidiyor.")

    class Http(HTTPConnection):
        def connect(self) -> None:
            super().connect()
            check(self.sock)

    class Https(HTTPSConnection):
        def connect(self) -> None:
            super().connect()
            check(self.sock)

    class HttpOnly(HTTPHandler):
        def http_open(self, req: Request) -> HTTPResponse:
            return self.do_open(Http, req)

    class HttpsOnly(HTTPSHandler):
        def https_open(self, req: Request) -> HTTPResponse:
            context = ssl.create_default_context()
            return self.do_open(Https, req, context=context)

    # Boş ProxyHandler ortamdaki vekil ayarlarını devre dışı bırakır.
    return build_opener(ProxyHandler({}), HttpOnly(), HttpsOnly(), hops)


class _Redirects(HTTPRedirectHandler):
    """Yönlendirmeleri kaydeder; her adımda adresi yeniden denetler (ör. ftp kabul edilmez)."""

    def __init__(self) -> None:
        self.urls: list[str] = []

    def redirect_request(
        self, req: Request, fp: IO[bytes], code: int, msg: str, headers: Any, newurl: str
    ) -> Request | None:
        newurl = normalize_url(newurl)
        self.urls.append(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _Timed:
    """Toplam indirme süresini sınırlar; damla damla veri gönderen site makineyi meşgul edemez."""

    def __init__(self, response: HTTPResponse, total_s: float) -> None:
        self._response = response
        self._deadline = time.monotonic() + total_s

    def read(self, size: int) -> bytes:
        if time.monotonic() > self._deadline:
            raise LinkError("Dosya çok yavaş indiği için kontrol edilemedi.")
        return self._response.read1(size)


# --------------------------------------------------------------------------- yardımcılar


def _file_name(headers: Message, final_url: str) -> str:
    parts = urlsplit(final_url)
    return headers.get_filename() or unquote(parts.path.rsplit("/", 1)[-1]) or "dosya"


def _reason(exc: object) -> str:
    if isinstance(exc, socket.gaierror):
        return "Site bulunamadı. Bağlantıyı kontrol edin."
    if isinstance(exc, ssl.SSLError):
        return "Sitenin güvenlik sertifikası geçersiz; bağlantıyı açmayın."
    if isinstance(exc, TimeoutError):
        return "Site zamanında yanıt vermedi."
    return "Siteye bağlanılamadı."
