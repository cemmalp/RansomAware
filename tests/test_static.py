from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from ransomaware.features import FEATURE_NAMES, vectorize
from ransomaware.static import StaticAnalyzer, extract_strings, shannon_entropy
from tests.conftest import SYSTEM_PE


def test_entropy_bounds() -> None:
    assert shannon_entropy(b"") == 0.0
    assert shannon_entropy(b"aaaa") == 0.0
    assert shannon_entropy(bytes(range(256))) == pytest.approx(8.0)


def test_extract_ascii_and_utf16() -> None:
    data = (
        b"\x00\x01hello world\x00"
        + "geniş metin".encode("ascii", "ignore")
        + "UNICODE".encode("utf-16-le")
    )
    found = extract_strings(data)
    assert "hello world" in found
    assert "UNICODE" in found


def test_non_pe_text_file_with_indicators(tmp_path: Path) -> None:
    content = b"cmd /c vssadmin delete shadows /all /quiet\nYour files have been encrypted\n"
    path = tmp_path / "note.txt"
    path.write_bytes(content)

    report = StaticAnalyzer().analyze(path, hashlib.sha256(content).hexdigest())

    assert report.is_pe is False
    assert report.parse_error
    ids = {f.id for f in report.findings}
    assert "S-recovery_inhibition" in ids
    assert "S-ransom_note" in ids


@pytest.mark.windows_pe
@pytest.mark.skipif(not SYSTEM_PE.is_file(), reason="Windows sistem PE dosyası yok")
def test_real_benign_pe() -> None:
    data = SYSTEM_PE.read_bytes()
    report = StaticAnalyzer().analyze(SYSTEM_PE, hashlib.sha256(data).hexdigest())

    assert report.is_pe
    assert report.sections
    assert report.imports
    assert all("!" in i for i in report.imports)
    assert not any(f.category == "recovery_inhibition" for f in report.findings)

    feats = vectorize(report, None)
    assert tuple(feats) == FEATURE_NAMES
    assert feats["is_pe"] == 1.0
    assert feats["has_dynamic"] == 0.0


@pytest.mark.parametrize(
    ("line", "is_note"),
    [
        (b"from ransomaware.log import get_logger  # D:\\RansomAware", False),
        (b"open('README.txt')  # ransomware sample list", False),
        (b"ransomware ransomware pay the ransom now", True),
        (b"ransomware: all your files are encrypted", True),
    ],
)
def test_topic_word_alone_is_not_a_ransom_note(line: bytes, is_note: bool) -> None:
    findings = StaticAnalyzer().analyze_bytes(line, "0" * 64, "a.py").findings
    assert any(f.category == "ransom_note" for f in findings) is is_note
