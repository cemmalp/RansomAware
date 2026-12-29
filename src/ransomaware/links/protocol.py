"""Bilgisayar ile sanal makine arasındaki mesajlar ve ortak denetimler."""

from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field

from ransomaware.domain import Evidence

# Tarayıcıdaki bir sayfa bu başlığı izinsiz gönderemez; işçiyi yalnızca sunucumuz kullanır.
HEADER = "X-RansomAware-Link"
MAX_URL = 2_048

_PACKAGE = Path(__file__).resolve().parent.parent
# Sanal makinede kanıtı üreten kod; biri değişince makinedeki kopya da yenilenmelidir.
_EVIDENCE_CODE = ("static", "features", "links", "archive.py", "decision.py")


class LinkError(ValueError):
    """Kullanıcıya gösterilebilecek bağlantı hatası."""


class LinkRequest(BaseModel):
    url: str = Field(min_length=1, max_length=MAX_URL)


class LinkReport(BaseModel):
    """Sanal makinenin yanıtı. Web sayfalarında ``evidence`` boştur: ortada dosya yoktur."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    host: str = Field(max_length=300)
    final_host: str = Field(max_length=300)
    encrypted: bool
    evidence: Evidence | None


class WorkerHealth(BaseModel):
    fingerprint: str


def normalize_url(text: str) -> str:
    """Bağlantıyı denetler; ``https://`` yazılmadıysa ekler, Türkçe harfleri kodlar."""
    text = text.strip()
    if "://" not in text:
        text = f"https://{text}"
    if len(text) > MAX_URL or any(c.isspace() or not c.isprintable() for c in text):
        raise LinkError("Bağlantı geçersiz.")
    try:
        parts = urlsplit(text)
        port = parts.port
        host = (parts.hostname or "").encode("idna").decode("ascii")
    except ValueError as exc:  # UnicodeError de bir ValueError'dır
        raise LinkError("Bağlantı geçersiz.") from exc
    if parts.scheme.lower() not in {"http", "https"}:
        raise LinkError("Yalnızca http ve https bağlantıları kontrol edilebilir.")
    if not host:
        raise LinkError("Bağlantı geçersiz.")
    if "@" in parts.netloc:
        # https://banka.com@kotu.site gibi adresler gerçek siteyi gizler.
        raise LinkError("Bağlantı gerçek site adını gizliyor (@ işareti); açmayın.")
    netloc = f"[{host}]" if ":" in host else host
    if port is not None:
        netloc += f":{port}"
    path = quote(parts.path, safe="/%:@!$&'()*+,;=~")
    query = quote(parts.query, safe="/%:@!$&'()*+,;=~?")
    return urlunsplit((parts.scheme.lower(), netloc, path, query, ""))


@lru_cache(maxsize=4)
def fingerprint(model_path: Path) -> str:
    """İnceleme kodunun ve modelin özeti; iki taraf farklıysa sanal makine eskimiştir."""
    digest = hashlib.sha256()
    for name in _EVIDENCE_CODE:
        root = _PACKAGE / name
        for file in sorted(root.rglob("*.py")) if root.is_dir() else [root]:
            digest.update(file.relative_to(_PACKAGE).as_posix().encode())
            # Windows ve Linux kopyalarının satır sonları farklı olabilir.
            digest.update(file.read_bytes().replace(b"\r\n", b"\n"))
    if model_path.is_file():
        digest.update(model_path.read_bytes())
    return digest.hexdigest()
