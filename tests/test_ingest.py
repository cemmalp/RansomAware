from __future__ import annotations

import hashlib
import io
from pathlib import Path

import pytest

from ransomaware.ingest import SampleResolver, SourceError


def _resolver(tmp_path: Path, max_bytes: int = 1024) -> SampleResolver:
    return SampleResolver(tmp_path / "q", max_bytes=max_bytes)


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("..\\..\\fatura.pdf.exe", "fatura.pdf.exe"),
        ("../../fatura.pdf.exe", "fatura.pdf.exe"),
        ("C:\\Users\\x\\rapor.docx", "rapor.docx"),
        ("..", "upload"),
        ("", "upload"),
    ],
)
def test_upload_name_drops_client_path_on_any_os(tmp_path: Path, given: str, expected: str) -> None:
    sample = _resolver(tmp_path).from_stream(io.BytesIO(b"abc"), display_name=given, origin="t")
    assert sample.display_name == expected


def test_local_file(tmp_path: Path) -> None:
    p = tmp_path / "a.bin"
    p.write_bytes(b"abc")
    sample = _resolver(tmp_path).resolve(str(p))
    assert sample.sha256 == hashlib.sha256(b"abc").hexdigest()
    assert sample.size == 3
    assert sample.display_name == "a.bin"


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(SourceError):
        _resolver(tmp_path).resolve(str(tmp_path / "yok.exe"))


def test_size_limit(tmp_path: Path) -> None:
    p = tmp_path / "big.bin"
    p.write_bytes(b"x" * 2048)
    with pytest.raises(SourceError, match="sınır"):
        _resolver(tmp_path).resolve(str(p))


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://host/x.exe", "javascript://x"])
def test_disallowed_schemes(tmp_path: Path, url: str) -> None:
    with pytest.raises(SourceError, match="http/https"):
        _resolver(tmp_path).resolve(url)


def test_empty_input(tmp_path: Path) -> None:
    with pytest.raises(SourceError):
        _resolver(tmp_path).resolve("   ")
