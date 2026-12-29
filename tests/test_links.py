"""Bağlantı kontrolü testleri. Sanal makine ve internet kullanılmaz; siteler yereldir."""

from __future__ import annotations

import hashlib
import http.server
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ransomaware.api import create_app
from ransomaware.api.links import link_warnings
from ransomaware.config import Settings
from ransomaware.dynamic import LocalReportStore
from ransomaware.ingest import SampleResolver
from ransomaware.links.checker import LinkChecker, MachineState
from ransomaware.links.fetch import Fetched, fetch, is_public
from ransomaware.links.machine import MachineError, VirtualBoxMachine
from ransomaware.links.protocol import HEADER, LinkError, LinkReport, fingerprint, normalize_url
from ransomaware.links.worker import create_worker
from ransomaware.pipeline import AnalysisPipeline
from ransomaware.static import StaticAnalyzer
from tests.conftest import make_evidence, sign_in

SCRIPT = b"@echo off\r\nvssadmin delete shadows /all /quiet\r\n"
PAGE = b"<!doctype html><html><script>1</script>merhaba</html>"


def _pipeline(settings: Settings) -> AnalysisPipeline:
    return AnalysisPipeline(
        settings,
        resolver=SampleResolver(settings.quarantine_dir, max_bytes=settings.max_file_bytes),
        analyzer=StaticAnalyzer(),
        reports=LocalReportStore(settings.reports_dir),
    )


# --------------------------------------------------------------------------- adres


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (" ornek.com/a.exe ", "https://ornek.com/a.exe"),
        ("HTTP://Ornek.com:81/a?b=c#d", "http://ornek.com:81/a?b=c"),
        ("https://örnek.com/ödev%20son.pdf", "https://xn--rnek-4qa.com/%C3%B6dev%20son.pdf"),
        ("http://[2001:db8::1]/x", "http://[2001:db8::1]/x"),
    ],
)
def test_url_is_normalized(text: str, expected: str) -> None:
    assert normalize_url(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "file:///C:/Windows/win.ini",
        "ftp://ornek.com/a",
        "https://",
        "https://banka.com@kotu.site/a.exe",
        "https://ornek.com/a b",
        "https://ornek.com/a\r\nHost: x",
        "https://ornek.com:99999/",
        "https://" + "a" * 3000,
    ],
)
def test_bad_urls_are_refused(text: str) -> None:
    with pytest.raises(LinkError):
        normalize_url(text)


@pytest.mark.parametrize(
    ("address", "public"),
    [
        ("93.184.215.14", True),
        ("2606:4700::1111", True),
        ("127.0.0.1", False),
        ("10.0.2.2", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),
        ("::1", False),
        ("::ffff:192.168.1.1", False),
        ("fe80::1%eth0", False),
    ],
)
def test_only_internet_addresses_are_public(address: str, public: bool) -> None:
    assert is_public(address) is public


# --------------------------------------------------------------------------- indirme


class _Site(http.server.BaseHTTPRequestHandler):
    hits: list[str]

    def do_GET(self) -> None:
        type(self).hits.append(self.path)
        match self.path:
            case "/kisa":
                self._reply(302, b"", Location="/indir/arac.bat")
            case "/ftp":
                self._reply(302, b"", Location="ftp://127.0.0.1/a")
            case "/sayfa":
                self._reply(200, PAGE, **{"Content-Type": "text/html; charset=utf-8"})
            case "/sahte-sayfa":
                self._reply(200, SCRIPT, **{"Content-Type": "text/html"})
            case "/ek":
                name = 'attachment; filename="..\\\\..\\\\kur.bat"'
                self._reply(200, SCRIPT, **{"Content-Disposition": name})
            case "/yarim":
                self.send_response(200)
                self.send_header("Content-Length", "1000")
                self.end_headers()
                self.wfile.write(b"yarim")
            case "/indir/arac.bat":
                self._reply(200, SCRIPT)
            case _:
                self._reply(404, b"yok")

    def _reply(self, code: int, body: bytes, **headers: str) -> None:
        self.send_response(code)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_: Any) -> None:
        pass


@pytest.fixture
def site() -> Iterator[str]:
    _Site.hits = []
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def _fetch(url: str, folder: Path, **kw: Any) -> Fetched:
    return fetch(url, SampleResolver(folder, max_bytes=1024), allowed=lambda _: True, **kw)


def test_local_network_is_never_contacted(site: str, tmp_path: Path) -> None:
    with pytest.raises(LinkError, match="yerel ağ"):
        fetch(f"{site}/indir/arac.bat", SampleResolver(tmp_path, max_bytes=1024))
    assert _Site.hits == []  # istek gönderilmeden bağlantı kesildi


def test_redirect_is_followed_and_reported(site: str, tmp_path: Path) -> None:
    got = _fetch(f"{site}/kisa", tmp_path)
    assert got.sample.display_name == "arac.bat"
    assert got.sample.sha256 == hashlib.sha256(SCRIPT).hexdigest()
    assert (got.encrypted, got.declared_page) == (False, False)


def test_attachment_name_cannot_carry_a_path(site: str, tmp_path: Path) -> None:
    assert _fetch(f"{site}/ek", tmp_path).sample.display_name == "kur.bat"


@pytest.mark.parametrize(
    ("path", "message"),
    [("/yok", "404"), ("/ftp", "http"), ("/yarim", "yarıda")],
)
def test_failed_downloads_are_explained(site: str, tmp_path: Path, path: str, message: str) -> None:
    with pytest.raises(LinkError, match=message):
        _fetch(f"{site}{path}", tmp_path)


def test_download_has_size_and_time_limits(site: str, tmp_path: Path) -> None:
    with pytest.raises(LinkError, match="boyut"):
        fetch(
            f"{site}/indir/arac.bat",
            SampleResolver(tmp_path, max_bytes=8),
            allowed=lambda _: True,
        )
    with pytest.raises(LinkError, match="yavaş"):
        _fetch(f"{site}/indir/arac.bat", tmp_path, total_s=-1)
    assert not list(tmp_path.iterdir())


# --------------------------------------------------------------------------- sanal makinedeki işçi


def _worker(settings: Settings) -> TestClient:
    app = create_worker(
        settings, _pipeline(settings), lambda url, r: fetch(url, r, allowed=lambda _: True)
    )
    return TestClient(app, headers={HEADER: "1"})


def test_worker_returns_evidence_and_keeps_no_file(settings: Settings, site: str) -> None:
    r = _worker(settings).post("/inspect", json={"url": f"{site}/kisa"})
    report = LinkReport.model_validate(r.json())
    assert report.evidence is not None
    assert any(f.id == "S-recovery_inhibition" for f in report.evidence.findings)
    assert not list(settings.quarantine_dir.iterdir())


def test_worker_tells_pages_from_files(settings: Settings, site: str) -> None:
    worker = _worker(settings)
    assert worker.post("/inspect", json={"url": f"{site}/sayfa"}).json()["evidence"] is None
    # Site "sayfa" dese de gelen bir komut dosyasıysa incelenir.
    assert worker.post("/inspect", json={"url": f"{site}/sahte-sayfa"}).json()["evidence"]


def test_worker_refuses_other_clients(settings: Settings) -> None:
    client = TestClient(create_worker(settings, _pipeline(settings)))
    assert client.get("/health").status_code == 403
    assert client.post("/inspect", json={"url": "https://ornek.com"}).status_code == 403


# --------------------------------------------------------------------------- makine


class FakeVBox:
    """VBoxManage yerine geçer; komutları kaydeder."""

    def __init__(self, *, locked: int = 0) -> None:
        self.calls: list[str] = []
        self.on = True
        self._locked = locked

    def __call__(self, *args: str) -> str:
        self.calls.append(args[0] if args[0] != "snapshot" else args[2])
        match args[0]:
            case "showvminfo":
                return f'VMState="{"running" if self.on else "poweroff"}"'
            case "controlvm":
                self.on = False
            case "startvm":
                self.on = True
            case "snapshot" if args[2] == "restore" and self._locked:
                self._locked -= 1
                raise MachineError("kilitli")
        return 'SnapshotName="temiz"\nSnapshotName-1="hazir"'


def _machine(settings: Settings, vbox: FakeVBox, reply: Any) -> VirtualBoxMachine:
    machine = VirtualBoxMachine(settings, run=vbox, boot_s=0.2, pause_s=0.01)
    machine._call = reply  # type: ignore[method-assign]
    return machine


def test_machine_always_starts_from_the_clean_snapshot(settings: Settings) -> None:
    vbox = FakeVBox(locked=2)
    current = f'{{"fingerprint": "{fingerprint(settings.model_path)}"}}'.encode()
    machine = _machine(settings, vbox, lambda *_, **__: current)
    machine.reset(threading.Event())
    steps = [c for c in vbox.calls if c != "showvminfo"]
    # Önce kapatılır; kilit açılana kadar temiz kayda dönüş yeniden denenir.
    assert steps == ["controlvm", "restore", "restore", "restore", "startvm"]
    assert not machine.outdated


def test_outdated_and_silent_machines_are_noticed(settings: Settings) -> None:
    machine = _machine(settings, FakeVBox(), lambda *_, **__: b'{"fingerprint": "eski"}')
    machine.reset(threading.Event())
    assert machine.outdated

    def silent(*_: Any, **__: Any) -> bytes:
        raise ConnectionRefusedError

    with pytest.raises(MachineError, match="zamanında"):
        _machine(settings, FakeVBox(), silent).reset(threading.Event())


def test_machine_needs_its_snapshot(settings: Settings) -> None:
    other = settings.model_copy(update={"link_vm_snapshot": "yok"})
    assert VirtualBoxMachine(settings, run=FakeVBox()).available()
    assert not VirtualBoxMachine(other, run=FakeVBox()).available()


# --------------------------------------------------------------------------- hazır tutma


class FakeMachine:
    outdated = False

    def __init__(self, *, reply: LinkReport | Exception | None = None, ok: bool = True) -> None:
        self.log: list[str] = []
        self.installed = True
        self._reply = reply or LinkReport(
            host="ornek.com",
            final_host="ornek.com",
            encrypted=True,
            evidence=make_evidence(probability=None),
        )
        self._ok = ok

    def available(self) -> bool:
        return self.installed

    def reset(self, cancelled: threading.Event) -> None:
        self.log.append("reset")
        if not self._ok:
            raise MachineError("açılmadı")

    def stop(self) -> None:
        self.log.append("stop")

    def inspect(self, url: str) -> LinkReport:
        self.log.append(url)
        if isinstance(self._reply, Exception):
            raise self._reply
        return self._reply


def _wait(checker: LinkChecker, state: MachineState) -> None:
    deadline = time.monotonic() + 5
    while checker.state is not state:
        assert time.monotonic() < deadline, checker.state
        time.sleep(0.005)


@pytest.mark.parametrize("reply", [None, LinkError("404"), MachineError("koptu")])
def test_every_link_gets_a_clean_machine(reply: Exception | None) -> None:
    machine = FakeMachine(reply=reply)
    checker = LinkChecker(machine)
    for url in ("a", "b"):
        if reply is None:
            checker.inspect(url)
        else:
            with pytest.raises(type(reply)):
                checker.inspect(url)
    _wait(checker, MachineState.READY)
    assert machine.log == ["reset", "a", "reset", "b", "reset"]
    checker.close()
    assert machine.log[-1] == "stop"


def test_simultaneous_links_do_not_share_a_machine() -> None:
    machine = FakeMachine()
    checker = LinkChecker(machine)
    threads = [threading.Thread(target=checker.inspect, args=(str(i),)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    _wait(checker, MachineState.READY)
    assert machine.log[::2] == ["reset"] * 5
    assert sorted(machine.log[1::2]) == ["0", "1", "2", "3"]


def test_failed_start_is_reported_and_can_be_retried() -> None:
    machine = FakeMachine(ok=False)
    checker = LinkChecker(machine)
    with pytest.raises(MachineError, match="açılamadı"):
        checker.inspect("a")
    machine._ok = True
    checker.inspect("a")


def test_idle_machine_is_switched_off() -> None:
    machine = FakeMachine()
    checker = LinkChecker(machine, idle_s=0.05)
    checker.prepare()
    _wait(checker, MachineState.READY)
    _wait(checker, MachineState.OFF)
    time.sleep(0.05)
    assert machine.log == ["reset", "stop"]


# --------------------------------------------------------------------------- API


def _api(settings: Settings, machine: FakeMachine) -> TestClient:
    app = create_app(settings, lambda _: _pipeline(settings), link_checker=LinkChecker(machine))
    return TestClient(app, base_url="http://127.0.0.1:8000", headers=sign_in(settings))


def test_link_result_is_decided_on_this_computer(settings: Settings) -> None:
    client = _api(settings, FakeMachine())
    assert client.get("/v1/links").json() == {"available": True, "state": "off"}
    body = client.post("/v1/links", json={"url": "ornek.com/a.exe"}).json()
    assert body["warnings"] == []
    assert body["analysis"]["risk_level"] == "belirsiz"  # model yokken güvenli denmez
    # Sohbet için kanıt saklanır, dosya saklanmaz.
    assert list(settings.recent_evidence_dir.glob("*.json"))
    assert not settings.quarantine_dir.exists()


def test_web_page_has_no_verdict(settings: Settings) -> None:
    page = LinkReport(host="a.com", final_host="b.com", encrypted=False, evidence=None)
    body = _api(settings, FakeMachine(reply=page)).post("/v1/links", json={"url": "a.com"}).json()
    assert body["analysis"] is None
    assert len(body["warnings"]) == 2


@pytest.mark.parametrize(
    ("reply", "url", "code"),
    [
        (None, "file:///etc/passwd", 422),
        (None, "http://192.168.1.1/", 422),
        (None, "localhost:8000", 422),
        (LinkError("Site bulunamadı."), "a.com", 422),
        (MachineError("koptu"), "a.com", 503),
    ],
)
def test_link_errors(settings: Settings, reply: Exception | None, url: str, code: int) -> None:
    machine = FakeMachine(reply=reply)
    r = _api(settings, machine).post("/v1/links", json={"url": url})
    assert r.status_code == code
    if reply is None:
        assert machine.log == []  # hatalı bağlantı makineyi harcamaz


def test_missing_machine_and_login(settings: Settings) -> None:
    machine = FakeMachine()
    machine.installed = False
    client = _api(settings, machine)
    assert client.get("/v1/links").json()["available"] is False
    assert client.post("/v1/links/prepare").status_code == 409
    assert client.post("/v1/links", json={"url": "a.com"}).status_code == 409
    client.headers.pop("Authorization")
    assert client.post("/v1/links", json={"url": "a.com"}).status_code == 401


def test_machine_closes_with_the_server(settings: Settings) -> None:
    machine = FakeMachine()
    with _api(settings, machine) as client:
        assert client.post("/v1/links/prepare").json()["state"] in {"starting", "ready"}
    assert machine.log[-1] == "stop"


def test_warnings_describe_the_link_itself() -> None:
    def warn(host: str, final: str, encrypted: bool = True) -> list[str]:
        return link_warnings(
            LinkReport(host=host, final_host=final, encrypted=encrypted, evidence=None)
        )

    assert warn("www.a.com", "a.com") == []
    assert "b.com" in warn("a.com", "b.com")[0]
    assert "IP adresi" in warn("8.8.8.8", "8.8.8.8")[0]
    assert "özel harfler" in warn("xn--pple-43d.com", "xn--pple-43d.com")[0]
    assert "şifresiz" in warn("a.com", "a.com", encrypted=False)[0]
