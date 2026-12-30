"""İndirilenler izleyicisi ve bildirimler. Dosyalar sentetiktir, hiçbiri çalıştırılmaz."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from ransomaware.config import Settings
from ransomaware.domain import AnalysisMode, AnalysisResult, RiskLevel
from ransomaware.ingest import SourceError
from ransomaware.notify import TOAST_SCRIPT, WindowsToastNotifier
from ransomaware.pipeline import AnalysisPipeline
from ransomaware.text import clean_text
from ransomaware.watch import DownloadWatcher
from tests.conftest import make_evidence


def _result(level: RiskLevel) -> AnalysisResult:
    return AnalysisResult(
        evidence=make_evidence(), mode=AnalysisMode.MODEL_ONLY, risk_level=level, explanation="x"
    )


class _Fake:
    def __init__(self, level: RiskLevel = RiskLevel.SUSPICIOUS) -> None:
        self.level = level
        self.analyzed: list[str] = []
        self.notified: list[str] = []
        self.error: Exception | None = None

    def analyze(self, path: Path) -> AnalysisResult:
        if self.error is not None:
            raise self.error
        self.analyzed.append(path.name)
        return _result(self.level)

    def notify(self, path: Path, _r: AnalysisResult) -> None:
        self.notified.append(path.name)


def _watcher(folder: Path, fake: _Fake) -> DownloadWatcher:
    w = DownloadWatcher(folder, fake.analyze, fake.notify)
    w.prime()
    return w


def test_existing_files_are_skipped_and_new_ones_wait_until_stable(tmp_path: Path) -> None:
    (tmp_path / "eski.exe").write_bytes(b"eski")
    fake = _Fake()
    w = _watcher(tmp_path, fake)

    (tmp_path / "yeni.exe").write_bytes(b"yeni")
    assert w.poll() == []  # ilk görüş: boyutun sabitlenmesi beklenir
    assert [p.name for p, _ in w.poll()] == ["yeni.exe"]
    assert w.poll() == []  # aynı dosya ikinci kez incelenmez
    assert fake.analyzed == ["yeni.exe"] and fake.notified == ["yeni.exe"]


def test_downloads_in_progress_are_not_inspected(tmp_path: Path) -> None:
    fake = _Fake()
    w = _watcher(tmp_path, fake)

    # Chrome/Edge: geçici uzantıyla iner, bitince yeniden adlandırılır
    partial = tmp_path / "kurulum.exe.crdownload"
    partial.write_bytes(b"yarim")
    # Firefox: asıl adla boş dosya ve yanında .part
    (tmp_path / "belge.pdf").write_bytes(b"")
    (tmp_path / "belge.pdf.part").write_bytes(b"veri")
    for _ in range(3):
        w.poll()
    assert fake.analyzed == []

    partial.rename(tmp_path / "kurulum.exe")
    (tmp_path / "belge.pdf.part").unlink()
    (tmp_path / "belge.pdf").write_bytes(b"%PDF-1.4")
    w.poll()
    w.poll()
    assert sorted(fake.analyzed) == ["belge.pdf", "kurulum.exe"]


def test_changed_file_is_inspected_again(tmp_path: Path) -> None:
    fake = _Fake()
    w = _watcher(tmp_path, fake)
    f = tmp_path / "a.exe"
    f.write_bytes(b"1")
    w.poll()
    w.poll()
    f.write_bytes(b"22")
    os.utime(f, ns=(1, 1))
    w.poll()
    w.poll()
    assert fake.analyzed == ["a.exe", "a.exe"]


def test_only_risky_results_are_notified(tmp_path: Path) -> None:
    fake = _Fake(RiskLevel.SAFE)
    w = _watcher(tmp_path, fake)
    (tmp_path / "temiz.txt").write_bytes(b"merhaba")
    w.poll()
    assert len(w.poll()) == 1
    assert fake.notified == []


def test_locked_file_is_retried_and_bad_file_is_skipped(tmp_path: Path) -> None:
    fake = _Fake()
    w = _watcher(tmp_path, fake)
    (tmp_path / "kilitli.exe").write_bytes(b"x")
    fake.error = PermissionError()
    w.poll()
    assert w.poll() == []
    fake.error = None
    assert [p.name for p, _ in w.poll()] == ["kilitli.exe"]

    (tmp_path / "dev.iso").write_bytes(b"x")
    fake.error = SourceError("çok büyük")
    w.poll()
    w.poll()
    fake.error = None
    assert w.poll() == []  # bir kez denendi, tekrar denenmez


def test_real_pipeline_flags_a_dangerous_download(settings: Settings, tmp_path: Path) -> None:
    folder = tmp_path / "Downloads"
    folder.mkdir()
    pipeline = AnalysisPipeline.from_settings(settings, with_agents=False)
    fake = _Fake()
    w = DownloadWatcher(
        folder, lambda p: pipeline.analyze(str(p), AnalysisMode.MODEL_ONLY), fake.notify
    )
    w.prime()
    (folder / "fatura.pdf.bat").write_bytes(b"vssadmin delete shadows /all\r\nformat d:")
    w.poll()
    ((_path, result),) = w.poll()
    assert result.risk_level is RiskLevel.HIGH_RISK
    assert fake.notified == ["fatura.pdf.bat"]
    assert not list(settings.quarantine_dir.glob("*"))  # kişisel dosyanın kopyası alınmaz


def test_toast_passes_text_as_data(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []

    def fake_run(args: list[str], **kw: Any) -> subprocess.CompletedProcess[bytes]:
        calls.append({"args": args, **kw})
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    evil = "a'); Remove-Item C:\\ -Recurse; ('\u202efdp.exe"
    WindowsToastNotifier().show("RansomAware: Şüpheli", evil)

    (call,) = calls
    assert call["args"][-1] == TOAST_SCRIPT  # komut her zaman sabit
    # Adıyla çağrılsaydı bulunulan klasördeki sahte bir powershell.exe çalışabilirdi.
    assert call["args"][0].endswith("powershell.exe") and "System32" in call["args"][0]
    assert "Remove-Item" not in " ".join(call["args"])
    text = call["env"]["RANSOMAWARE_TOAST_TEXT"]
    assert "Remove-Item" in text and "\u202e" not in text


def test_clean_text_limits_length() -> None:
    assert clean_text("a\x00b\u200fc", 10) == "abc"
    assert clean_text("x" * 50, 10) == "x" * 9 + "…"
