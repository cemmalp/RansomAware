"""Dosya yolu / URL çözümleme.

Güvenlik ilkeleri:
* Dosya **hiçbir koşulda çalıştırılmaz**; yalnızca bayt olarak okunur.
* URL'ler yalnızca ``http``/``https`` olabilir; indirilen dosya karantina dizinine
  uzantısız, salt okunur olarak ``<sha256>.sample`` adıyla yazılır.
* Boyut sınırı aşıldığında indirme/okuma durdurulur.
* URL ile analiz, kullanıcı makinesinde değil izole analiz ortamında çalıştırılmalıdır.
"""

from __future__ import annotations

import hashlib
import os
import stat
import tempfile
import urllib.request
from pathlib import Path, PureWindowsPath
from typing import BinaryIO
from urllib.parse import unquote, urlparse

from ransomaware.domain import SampleFile
from ransomaware.log import get_logger

log = get_logger(__name__)

_CHUNK = 1024 * 1024
_ALLOWED_SCHEMES = frozenset({"http", "https"})


def _base_name(name: str) -> str:
    """İstemciden gelen addan yol parçalarını atar; sunucunun işletim sisteminden bağımsızdır.

    ``PureWindowsPath`` hem ``/`` hem ``\\`` ayırıcısını tanır; Linux'taki ``Path`` ise ``\\``
    karakterini dosya adının parçası sayar ve ``..\\..\\x.exe`` adını olduğu gibi bırakır.
    """
    base = PureWindowsPath(name).name
    return "" if base in {".", ".."} else base


class SourceError(ValueError):
    """Girdi çözümlenemediğinde veya güvenlik koşulunu sağlamadığında fırlatılır."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_url(target: str) -> bool:
    return "://" in target


class SampleResolver:
    def __init__(
        self,
        quarantine_dir: Path,
        *,
        max_bytes: int,
        timeout_s: float = 30.0,
    ) -> None:
        self._quarantine = quarantine_dir
        self._max_bytes = max_bytes
        self._timeout = timeout_s

    def resolve(self, target: str) -> SampleFile:
        target = target.strip()
        if not target:
            raise SourceError("Boş girdi.")
        if _is_url(target):
            return self._download(target)
        return self._local(Path(target).expanduser())

    # ------------------------------------------------------------------ yerel dosya

    def _local(self, path: Path) -> SampleFile:
        if not path.is_file():
            raise SourceError(f"Dosya bulunamadı: {path}")
        size = path.stat().st_size
        if size > self._max_bytes:
            raise SourceError(f"Dosya boyutu sınırı aşıyor ({size} > {self._max_bytes} bayt).")
        return SampleFile(
            path=path.resolve(),
            sha256=sha256_file(path),
            size=size,
            origin=str(path),
            display_name=path.name,
        )

    # ------------------------------------------------------------------ URL

    def _download(self, url: str) -> SampleFile:
        parsed = urlparse(url)
        if parsed.scheme.lower() not in _ALLOWED_SCHEMES or not parsed.netloc:
            raise SourceError("Yalnızca http/https bağlantıları desteklenir.")

        request = urllib.request.Request(url, headers={"User-Agent": "RansomAware/0.1"})  # noqa: S310 - şema yukarıda doğrulandı
        with urllib.request.urlopen(request, timeout=self._timeout) as resp:  # noqa: S310
            final, sha, size = self._quarantine_stream(resp)

        name = _base_name(unquote(parsed.path)) or parsed.netloc
        log.info("URL karantinaya indirildi: %s -> %s", parsed.netloc, final.name)
        return SampleFile(path=final, sha256=sha, size=size, origin=url, display_name=name)

    # ------------------------------------------------------------------ yükleme (API)

    def from_stream(self, stream: BinaryIO, *, display_name: str, origin: str) -> SampleFile:
        """Yüklenen dosyayı (ör. mobil uygulamadan) karantinaya yazar; dosya çalıştırılmaz."""
        final, sha, size = self._quarantine_stream(stream)
        name = _base_name(display_name) or "upload"  # istemcinin verdiği yol parçaları atılır
        log.info("Yüklenen dosya karantinaya alındı: %s", final.name)
        return SampleFile(path=final, sha256=sha, size=size, origin=origin, display_name=name)

    def _quarantine_stream(self, stream: BinaryIO) -> tuple[Path, str, int]:
        """Akışı boyut sınırıyla ``<sha256>.sample`` olarak, uzantısız ve salt okunur yazar."""
        self._quarantine.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        size = 0
        fd, tmp_name = tempfile.mkstemp(dir=self._quarantine, suffix=".part")
        tmp = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as out:
                for chunk in iter(lambda: stream.read(_CHUNK), b""):
                    size += len(chunk)
                    if size > self._max_bytes:
                        raise SourceError("Dosya boyut sınırını aşıyor.")
                    digest.update(chunk)
                    out.write(chunk)
            sha = digest.hexdigest()
            final = self._quarantine / f"{sha}.sample"
            if final.exists():
                tmp.unlink()
            else:
                tmp.replace(final)
                final.chmod(stat.S_IREAD)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
        return final, sha, size
