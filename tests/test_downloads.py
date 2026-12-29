"""Uygulamadan açılıp kapatılan indirme kontrolü. Dosyalar sentetik ve zararsızdır."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ransomaware.accounts import AccountStore
from ransomaware.api import create_app
from ransomaware.api.downloads import DownloadGuard
from ransomaware.config import Settings
from ransomaware.domain import AnalysisResult
from ransomaware.pipeline import AnalysisPipeline
from ransomaware.watch import DownloadWatcher
from tests.conftest import sign_in

NOTE = b"vssadmin delete shadows /all\r\nformat d:"


class _Notes:
    def __init__(self) -> None:
        self.shown: list[tuple[str, str]] = []

    def show(self, title: str, text: str) -> None:
        self.shown.append((title, text))


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    d = tmp_path / "Downloads"
    d.mkdir()
    (d / "eski.bat").write_bytes(NOTE)
    return d


@pytest.fixture
def notes() -> _Notes:
    return _Notes()


@pytest.fixture
def guard(settings: Settings, folder: Path, notes: _Notes) -> Iterator[DownloadGuard]:
    g = DownloadGuard(
        lambda: AnalysisPipeline.from_settings(settings, with_agents=False),
        AccountStore(settings.accounts_db),
        allowed=True,
        folder=folder,
        notifier=notes,
        interval_s=0.02,
    )
    yield g
    g.stop()


def _client(settings: Settings, guard: DownloadGuard, name: str = "ayse") -> TestClient:
    app = create_app(settings, download_guard=guard)
    return TestClient(app, base_url="http://127.0.0.1:8000", headers=sign_in(settings, name))


def _switch(client: TestClient, on: bool) -> dict[str, bool]:
    body: dict[str, bool] = client.post("/v1/downloads", json={"enabled": on}).json()
    return body


def _records(client: TestClient) -> list[dict[str, Any]]:
    return [i["record"] for i in client.get("/v1/history?kind=download").json()]


def _wait(done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 10
    while not done():
        assert time.monotonic() < deadline, "beklenen durum oluşmadı"
        time.sleep(0.02)


def test_switch_on_checks_new_files_and_keeps_a_history(
    settings: Settings, guard: DownloadGuard, folder: Path, notes: _Notes
) -> None:
    client = _client(settings, guard)
    off = client.get("/v1/downloads").json()
    assert off == {"available": True, "enabled": False}  # kendiliğinden açılmaz
    assert _switch(client, True) == {"available": True, "enabled": True}

    (folder / "fatura.pdf.bat").write_bytes(NOTE)
    (folder / "ders.txt").write_bytes(b"merhaba")
    _wait(lambda: len(_records(client)) == 2)

    found = {r["file_name"]: r["result"]["risk_level"] for r in _records(client)}
    assert found == {"fatura.pdf.bat": "yuksek_risk", "ders.txt": "guvenli"}  # eski.bat atlandı
    assert [t for t, _ in notes.shown] == ["RansomAware: Yüksek Risk"]
    assert (folder / "fatura.pdf.bat").read_bytes() == NOTE  # dosyaya dokunulmaz
    assert str(folder) not in client.get("/v1/history?kind=download").text

    assert _records(_client(settings, guard, "mehmet")) == []  # başka hesap göremez


def test_switch_off_stops_checking(settings: Settings, guard: DownloadGuard, folder: Path) -> None:
    client = _client(settings, guard)
    _switch(client, True)
    assert _switch(client, False)["enabled"] is False
    (folder / "sonra.bat").write_bytes(NOTE)
    time.sleep(0.2)
    assert _records(client) == []

    # Yeniden açılınca kapalıyken inen dosyalar değil, yalnızca yeni inenler incelenir.
    _switch(client, True)
    (folder / "yeni.txt").write_bytes(b"merhaba")
    _wait(lambda: len(_records(client)) == 1)
    assert _records(client)[0]["file_name"] == "yeni.txt"


def test_logout_stops_only_the_owners_watch(settings: Settings, guard: DownloadGuard) -> None:
    """Çıkış yapan kullanıcıdan sonra inen dosyalar onun geçmişine yazılmamalı."""
    ayse, mehmet = _client(settings, guard, "ayse"), _client(settings, guard, "mehmet")
    _switch(ayse, True)
    mehmet.post("/v1/logout")
    assert guard.status().enabled is True
    ayse.post("/v1/logout")
    assert guard.status().enabled is False


def test_password_change_hands_the_watch_to_the_remaining_session(
    settings: Settings, guard: DownloadGuard
) -> None:
    """İzlemeyi açan oturum kapanınca, kalan oturumun çıkışı izlemeyi yine durdurmalı."""
    opener, here = _client(settings, guard, "ayse"), _client(settings, guard, "ayse")
    _switch(opener, True)
    body = {"current_password": "test-parolasi", "new_password": "yepyeni-parola"}
    assert here.post("/v1/password", json=body).status_code == 204
    assert guard.status().enabled is True
    here.post("/v1/logout")
    assert guard.status().enabled is False


def test_not_available_when_open_to_the_network(settings: Settings, folder: Path) -> None:
    guard = DownloadGuard(
        lambda: pytest.fail("kurulmamalı"),
        AccountStore(settings.accounts_db),
        allowed=False,
        folder=folder,
    )
    client = _client(settings, guard)
    assert client.get("/v1/downloads").json()["available"] is False
    assert client.post("/v1/downloads", json={"enabled": True}).status_code == 409


def test_lan_server_disables_the_guard(settings: Settings) -> None:
    app = create_app(settings, local_only=False)
    client = TestClient(app, base_url="http://192.168.1.10:8000", headers=sign_in(settings))
    assert client.get("/v1/downloads").json()["available"] is False


def test_crashing_file_does_not_stop_the_watcher(tmp_path: Path) -> None:
    seen: list[str] = []

    def analyze(path: Path) -> AnalysisResult:
        seen.append(path.name)
        raise RuntimeError("ayrıştırıcı çöktü")

    w = DownloadWatcher(tmp_path, analyze, lambda *_: None)
    w.prime()
    (tmp_path / "a.exe").write_bytes(b"1")
    (tmp_path / "b.exe").write_bytes(b"2")
    assert w.poll() == []
    # İncelenemeyen dosya sessizce kaybolmaz ve güvenli sayılmaz.
    assert w.poll() == [(tmp_path / "a.exe", None), (tmp_path / "b.exe", None)]
    assert w.poll() == []
    assert seen == ["a.exe", "b.exe"]  # ikisi de birer kez denendi


def test_history_failure_does_not_stop_the_watch(
    settings: Settings, guard: DownloadGuard, folder: Path, notes: _Notes
) -> None:
    client = _client(settings, guard)
    _switch(client, True)
    AccountStore(settings.accounts_db).remove_user("ayse")  # açıkken hesap silindi
    (folder / "bir.bat").write_bytes(NOTE)
    _wait(lambda: len(notes.shown) == 1)
    (folder / "iki.bat").write_bytes(NOTE)
    _wait(lambda: len(notes.shown) == 2)
