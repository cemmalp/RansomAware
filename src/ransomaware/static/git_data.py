"""Git'in ``.git`` klasöründeki dahili dosyalarını tanır.

Bu dosyalar sıkıştırılmış sürüm kayıtlarıdır; Windows onları açamaz veya çalıştıramaz. Ada
güvenilmez: her birinin içindeki SHA-1 özeti yeniden hesaplanıp karşılaştırılır.
"""

from __future__ import annotations

import hashlib
import re
import zlib

from ransomaware.static.common import contains_pe, extension

_MAX_OBJECT = 32 * 1024 * 1024
_OBJECT_NAME = re.compile(r"[0-9a-f]{38}(?:[0-9a-f]{2})?")
_OBJECT_HEADER = re.compile(rb"(?:blob|tree|commit|tag) (\d{1,12})\x00")
_CHECKSUMMED = {
    b"PACK": "Git paketi",
    b"\xfftOc": "Git paket dizini",
    b"DIRC": "Git dosya listesi",
    b"RIDX": "Git paket dizini",
}


def git_label(data: bytes, name: str | None) -> str | None:
    """Doğrulanmış bir Git dosyasının türü; değilse ``None``."""
    # Uzantılı bir dosya (ör. .bat) Git verisi gibi başlayıp yine de çalışabilir.
    if extension(name) not in {"", ".pack", ".idx", ".rev"}:
        return None
    label = _CHECKSUMMED.get(data[:4])
    if label:
        intact = len(data) > 24 and hashlib.sha1(data[:-20]).digest() == data[-20:]  # noqa: S324
        return label if intact else None
    if name and _OBJECT_NAME.fullmatch(name) and data[:1] == b"\x78":
        return _object_label(data, name)
    return None


def _object_label(data: bytes, name: str) -> str | None:
    try:
        unpacker = zlib.decompressobj()
        content = unpacker.decompress(data, _MAX_OBJECT)
    except zlib.error:
        return None
    header = _OBJECT_HEADER.match(content)
    if not unpacker.eof or unpacker.unused_data or header is None:
        return None
    if int(header.group(1)) != len(content) - header.end():
        return None
    digest = hashlib.sha1(content).hexdigest()  # noqa: S324 - Git'in kendi özeti, güvenlik için değil
    # Depoya kaydedilmiş bir program da olabilir; o zaman temiz denmez.
    return "Git kaydı" if digest.endswith(name) and not contains_pe(content) else None
