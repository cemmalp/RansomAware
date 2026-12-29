"""Arşiv içi inceleme ve zararsız komut dosyası tanıma. Tüm örnekler sentetiktir."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from ransomaware.config import Settings
from ransomaware.domain import AnalysisMode, AnalysisResult, RiskLevel
from ransomaware.pipeline import AnalysisPipeline
from ransomaware.static.scripts import is_harmless_script


def _zip(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


def _scan(settings: Settings, tmp_path: Path, data: bytes) -> AnalysisResult:
    path = tmp_path / "ek.zip"
    path.write_bytes(data)
    pipeline = AnalysisPipeline.from_settings(settings, with_agents=False)
    return pipeline.analyze(str(path), AnalysisMode.MODEL_ONLY)


_CLEAN = {"not.txt": b"merhaba", "alt/liste.csv": b"a,b"}
_DANGEROUS = b"vssadmin delete shadows /all\r\nformat d:"


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        (_CLEAN, RiskLevel.SAFE),
        ({**_CLEAN, "a.py": b"import os"}, RiskLevel.SAFE),
        ({**_CLEAN, "a.py": b"exec(x)"}, RiskLevel.UNCERTAIN),
        ({**_CLEAN, "fatura.pdf.exe": b"x"}, RiskLevel.SUSPICIOUS),
        ({**_CLEAN, "a.bat": _DANGEROUS}, RiskLevel.HIGH_RISK),
        ({"ic.zip": _zip(_CLEAN)}, RiskLevel.SAFE),
        ({"ic.zip": _zip({"a.bat": _DANGEROUS})}, RiskLevel.HIGH_RISK),
        # Derinlik sınırının ötesi incelenmez, dolayısıyla güvenli de denmez
        ({"1.zip": _zip({"2.zip": _zip(_CLEAN)})}, RiskLevel.UNCERTAIN),
    ],
)
def test_archive_takes_the_riskiest_member(
    settings: Settings, tmp_path: Path, files: dict[str, bytes], expected: RiskLevel
) -> None:
    assert _scan(settings, tmp_path, _zip(files)).risk_level is expected


def test_encrypted_archive_is_never_safe(settings: Settings, tmp_path: Path) -> None:
    data = bytearray(_zip({"not.txt": b"merhaba"}))
    data[6] |= 1  # yerel başlıktaki şifreli bayrağı
    central = data.find(b"PK\x01\x02")
    data[central + 8] |= 1
    result = _scan(settings, tmp_path, bytes(data))
    assert result.risk_level is RiskLevel.UNCERTAIN
    assert "şifreli" in result.explanation


def test_limits_leave_archive_incomplete(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ransomaware.archive._Budget.__init__.__defaults__", (300, 1000))
    result = _scan(settings, tmp_path, _zip({"bomba.txt": b"a" * 100_000, "a.bat": _DANGEROUS}))
    archive = result.evidence.archive
    assert archive is not None and not archive.complete
    assert result.risk_level is RiskLevel.HIGH_RISK  # çalıştırılabilir dosya önce incelendi

    only_bomb = _scan(settings, tmp_path, _zip({"bomba.txt": b"a" * 100_000}))
    assert only_bomb.risk_level is RiskLevel.UNCERTAIN


def test_hidden_leading_archive_is_not_safe(settings: Settings, tmp_path: Path) -> None:
    data = _zip({"a.bat": _DANGEROUS}) + _zip(_CLEAN)
    assert _scan(settings, tmp_path, data).risk_level is not RiskLevel.SAFE


def test_member_names_are_cleaned(settings: Settings, tmp_path: Path) -> None:
    data = _zip({"../../x/fat\u202eura.pdf.exe": b"x"})
    finding = _scan(settings, tmp_path, data).evidence.findings[0]
    assert finding.id == "S-archived_risk"
    assert "\u202e" not in finding.description and ".." not in finding.description


@pytest.mark.parametrize(
    ("ext", "text"),
    [
        (
            ".bat",
            "@echo off\r\nrem not\r\n:: a\r\necho Selam (test)\r\necho.\r\npause\r\nexit /b 0",
        ),
        (".ps1", "# yorum\nWrite-Host 'selam'\nWrite-Output \"tamam\"\n"),
        (".py", "import math\n\ndef alan(r):\n    return math.pi * r ** 2\n\nprint(alan(3))\n"),
    ],
)
def test_harmless_scripts(ext: str, text: str) -> None:
    assert is_harmless_script(text.encode(), ext)


@pytest.mark.parametrize(
    ("ext", "text"),
    [
        (".bat", "echo a & del b"),
        (".bat", "echo a > b.txt"),
        (".bat", "echo a | cmd"),
        (".bat", "echo %x%"),
        (".bat", "rem a ^\r\ndel b"),
        (".bat", "echos"),
        (".bat", "pause.exe"),
        (".bat", "echo a\r\ncalc"),
        (".bat", "echo a\rcalc"),
        (".ps1", "Write-Host $(calc)"),
        (".ps1", 'Write-Host "$(calc)"'),
        (".ps1", "Write-Host a; calc"),
        (".ps1", "Write-Host (calc)"),
        (".ps1", "Write-Host a | iex"),
        (".ps1", "#requires -modules x"),
        (".ps1", "<# yorum #> calc"),
        (".py", "import os"),
        (".py", "from os import system"),
        (".py", "from . import math"),
        (".py", "open('a', 'w')"),
        (".py", "eval('1')"),
        (".py", "().__class__"),
        (".py", "import random\nrandom._os.system('x')"),
        (".py", "from random import _os"),
        (".py", "from random import *"),
        (".py", "bozuk("),
        (".vbs", "MsgBox 1"),
        (".reg", "Windows Registry Editor"),
    ],
)
def test_anything_unknown_is_not_harmless(ext: str, text: str) -> None:
    assert not is_harmless_script(text.encode(), ext)
