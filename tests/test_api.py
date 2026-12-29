"""Mobil API testleri. Yüklenen içerik sentetik baytlardır; gerçek zararlı yazılım kullanılmaz."""

from __future__ import annotations

import asyncio
import hashlib
from types import SimpleNamespace
from typing import Any

import anthropic
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ransomaware.api import create_app
from ransomaware.config import Settings
from ransomaware.dynamic import LocalReportStore
from ransomaware.evidence_store import EvidenceStore
from ransomaware.ingest import SampleResolver
from ransomaware.pipeline import AnalysisPipeline
from ransomaware.static import StaticAnalyzer
from tests.conftest import make_evidence, sign_in

PAYLOAD = b"sentetik test icerigi, PE degil"


LOCAL = "http://127.0.0.1:8000"


def _client(settings: Settings, *, agents_fail: bool = False) -> TestClient:
    def factory(with_agents: bool) -> AnalysisPipeline:
        if with_agents and agents_fail:
            raise anthropic.AnthropicError("API anahtarı yok")
        return AnalysisPipeline(
            settings,
            resolver=SampleResolver(settings.quarantine_dir, max_bytes=settings.max_file_bytes),
            analyzer=StaticAnalyzer(),
            reports=LocalReportStore(settings.reports_dir),
        )

    return TestClient(create_app(settings, factory), base_url=LOCAL, headers=sign_in(settings))


def _upload(client: TestClient, data: bytes = PAYLOAD, **kw: str):  # type: ignore[no-untyped-def]
    return client.post(
        "/v1/analyze",
        params={"mode": "model"},
        files={"file": ("..\\..\\fatura.pdf.exe", data)},
        **kw,
    )


def test_health(settings: Settings) -> None:
    r = _client(settings).get("/v1/health")
    assert r.status_code == 200
    assert r.json() == {
        "status": "ok",
        "api_version": "1",
        "model_loaded": False,
        "auth_required": False,
    }


def test_upload_is_deleted_and_never_reported_safe_without_model(settings: Settings) -> None:
    r = _upload(_client(settings))
    assert r.status_code == 200
    body = r.json()
    sha = hashlib.sha256(PAYLOAD).hexdigest()
    assert body["sha256"] == sha
    assert body["file_name"] == "fatura.pdf.exe"  # istemcinin yol parçaları atıldı
    assert 50 <= body["risk_score"] <= 79
    assert body["risk_level"] == "supheli"  # "fatura.pdf.exe" programı belge gibi gösteriyor
    assert body["details"] == []  # teknik ayrıntılar yalnızca ayrıntılı taramada
    assert "path" not in r.text and str(settings.quarantine_dir) not in r.text

    assert not list(settings.quarantine_dir.rglob("*"))  # analizden sonra kopya kalmaz


def test_oversized_upload_rejected(settings: Settings) -> None:
    small = settings.model_copy(update={"max_file_bytes": 8})
    r = _upload(_client(small))
    assert r.status_code == 413
    assert not list(small.quarantine_dir.glob("*"))


def test_api_key_required_when_configured(settings: Settings) -> None:
    keyed = settings.model_copy(update={"api_key": SecretStr("test-anahtar")})
    client = _client(keyed)
    assert client.get("/v1/health").status_code == 401
    assert client.get("/v1/health", headers={"X-API-Key": "yanlis"}).status_code == 401
    ok = client.get("/v1/health", headers={"X-API-Key": "test-anahtar"})
    assert ok.status_code == 200
    assert ok.json()["auth_required"] is True


def test_hash_lookup(settings: Settings) -> None:
    client = _client(settings)
    evidence = make_evidence(probability=None)
    sha = evidence.sample.sha256

    missing = client.get(f"/v1/hashes/{sha}")
    assert missing.status_code == 404

    EvidenceStore(settings.evidence_dir).put(evidence)
    found = client.get(f"/v1/hashes/{sha.upper()}")
    assert found.status_code == 200
    body = found.json()
    assert body["sha256"] == sha
    assert [f["id"] for f in body["findings"]] == ["S-recovery_inhibition"]
    assert "evidence" not in body["findings"][0]  # dosyadan çıkan ham dizgiler gönderilmez


@pytest.mark.parametrize("bad", ["abc", "z" * 64, "0" * 63])
def test_hash_lookup_rejects_malformed(settings: Settings, bad: str) -> None:
    assert _client(settings).get(f"/v1/hashes/{bad}").status_code == 422


def test_detailed_scan_works_without_agents(settings: Settings) -> None:
    client = _client(settings, agents_fail=True)
    r = client.post("/v1/analyze", params={"mode": "dual"}, files={"file": ("x.exe", PAYLOAD)})
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "model"  # ajan çalışmadıysa çalışmış gibi gösterilmez
    assert any("ajan" in n for n in body["notes"])
    assert body["details"][0]["label"] == "Dosya türü"


def test_missing_credentials_fall_back_to_local_scan(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Gerçek hat ile: SDK anahtarsız kurulur, hata ilk istekte 500 olarak çıkmamalı."""
    monkeypatch.setattr(
        "ransomaware.agents.llm.anthropic.Anthropic",
        lambda: SimpleNamespace(api_key=None, auth_token=None, credentials=None),
    )
    client = TestClient(create_app(settings), base_url=LOCAL, headers=sign_in(settings))
    r = client.post("/v1/analyze", params={"mode": "dual"}, files={"file": ("x.exe", PAYLOAD)})
    assert r.status_code == 200
    assert any("ajan" in n for n in r.json()["notes"])


def test_browser_requests_are_rejected(settings: Settings) -> None:
    """Bir web sitesi kullanıcının tarayıcısı üzerinden ücretli taramayı başlatamamalı."""
    client = _client(settings)
    r = client.post(
        "/v1/analyze",
        files={"file": ("a.txt", PAYLOAD)},
        headers={"Origin": "https://kotu-site.example"},
    )
    assert r.status_code == 403


def test_foreign_host_is_rejected_when_local(settings: Settings) -> None:
    client = _client(settings)
    assert client.get("/v1/health", headers={"Host": "kotu-site.example"}).status_code == 403
    for host in ("127.0.0.1:8000", "10.0.2.2:8000", "localhost", "[::1]:8000"):
        assert client.get("/v1/health", headers={"Host": host}).status_code == 200


def test_lan_mode_accepts_lan_address(settings: Settings) -> None:
    client = TestClient(create_app(settings, local_only=False), base_url="http://192.168.1.10:8000")
    assert client.get("/v1/health").status_code == 200


def test_api_docs_are_closed(settings: Settings) -> None:
    client = _client(settings)
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


# --------------------------------------------------------------------------- sohbet


class _FakeChat:
    """Claude API'ye gitmeyen sahte asistan; aldığı girdiyi saklar."""

    def __init__(self, fail: bool = False) -> None:
        self.calls: list[tuple[object, object, list[object]]] = []
        self.fail = fail

    def reply(self, evidence, verdict, history):  # type: ignore[no-untyped-def]
        from ransomaware.agents.llm import AgentError

        if self.fail:
            raise AgentError("sahte hata")
        self.calls.append((evidence, verdict, history))
        return "Bu dosyada yedekleri silen komutlar var."


def _chat_client(settings: Settings, agent: _FakeChat | None = None, *, off: bool = False):  # type: ignore[no-untyped-def]
    def chat_factory():  # type: ignore[no-untyped-def]
        if off:
            raise anthropic.AnthropicError("API anahtarı yok")
        return agent

    def factory(with_agents: bool) -> AnalysisPipeline:
        return AnalysisPipeline(
            settings,
            resolver=SampleResolver(settings.quarantine_dir, max_bytes=settings.max_file_bytes),
            analyzer=StaticAnalyzer(),
            reports=LocalReportStore(settings.reports_dir),
        )

    app = create_app(settings, factory, chat_factory=chat_factory)
    return TestClient(app, base_url=LOCAL, headers=sign_in(settings))


def _ask(client: TestClient, sha: str, *questions: str):  # type: ignore[no-untyped-def]
    messages = []
    for i, q in enumerate(questions):
        if i:
            messages.append({"role": "assistant", "content": "önceki yanıt"})
        messages.append({"role": "user", "content": q})
    body = {"sha256": sha, "risk_level": "supheli", "explanation": "x", "messages": messages}
    return client.post("/v1/chat", json=body)


def test_chat_answers_about_a_scanned_file(settings: Settings) -> None:
    agent = _FakeChat()
    client = _chat_client(settings, agent)
    sha = _upload(client).json()["sha256"]
    assert (settings.recent_evidence_dir / f"{sha}.json").is_file()  # yalnızca kanıt JSON'u

    r = _ask(client, sha, "Bu dosya neden şüpheli?")
    assert r.status_code == 200
    assert r.json() == {
        "answer": "Bu dosyada yedekleri silen komutlar var.",
        "remaining_questions": settings.chat_max_user_messages - 1,
    }
    evidence, verdict, history = agent.calls[0]
    assert evidence.sample.sha256 == sha  # type: ignore[attr-defined]
    assert verdict.risk_level.value == "supheli"  # type: ignore[attr-defined]
    assert history[-1].content == "Bu dosya neden şüpheli?"  # type: ignore[attr-defined]


def test_chat_unknown_file_is_404(settings: Settings) -> None:
    assert _ask(_chat_client(settings, _FakeChat()), "a" * 64, "Neden?").status_code == 404


def test_chat_limits_questions_and_length(settings: Settings) -> None:
    small = settings.model_copy(update={"chat_max_user_messages": 2, "chat_max_message_chars": 10})
    client = _chat_client(small, _FakeChat())
    sha = _upload(client).json()["sha256"]
    assert _ask(client, sha, "1", "2", "3").status_code == 429
    assert _ask(client, sha, "çok uzun bir soru").status_code == 422


def test_chat_last_message_must_be_user(settings: Settings) -> None:
    client = _chat_client(settings, _FakeChat())
    sha = _upload(client).json()["sha256"]
    body = {
        "sha256": sha,
        "risk_level": "supheli",
        "explanation": "x",
        "messages": [{"role": "assistant", "content": "merhaba"}],
    }
    assert client.post("/v1/chat", json=body).status_code == 422


def test_chat_without_credentials_or_on_failure(settings: Settings) -> None:
    client = _chat_client(settings, off=True)
    sha = _upload(client).json()["sha256"]
    r = _ask(client, sha, "Neden?")
    assert r.status_code == 503
    assert "Sohbet asistanı" in r.json()["detail"]

    failing = _chat_client(settings, _FakeChat(fail=True))
    assert _ask(failing, sha, "Neden?").status_code == 502


def test_recent_evidence_is_pruned(settings: Settings) -> None:
    small = settings.model_copy(update={"recent_evidence_limit": 2})
    client = _chat_client(small, _FakeChat())
    for i in range(4):
        _upload(client, PAYLOAD + bytes([i]))
    assert len(list(small.recent_evidence_dir.glob("*.json"))) == 2


# --------------------------------------------------------------------------- gövde okunmadan ret


def _call_raw(app: Any, headers: dict[str, str], chunks: int) -> tuple[int, int]:
    """Uygulamayı doğrudan ASGI ile çağırır; (durum kodu, okunan parça sayısı) döndürür."""
    head = b'--b\r\nContent-Disposition: form-data; name="file"; filename="a"\r\n\r\n'
    read = 0
    status = 0

    async def receive() -> dict[str, Any]:
        nonlocal read
        read += 1
        body = head if read == 1 else b"A" * 65536
        return {"type": "http.request", "body": body, "more_body": read < chunks}

    async def send(message: dict[str, Any]) -> None:
        nonlocal status
        status = message.get("status", status)

    raw = {"host": "127.0.0.1", "content-type": "multipart/form-data; boundary=b", **headers}
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "POST",
        "path": "/v1/analyze",
        "raw_path": b"/v1/analyze",
        "root_path": "",
        "scheme": "http",
        "query_string": b"mode=model",
        "headers": [(k.encode(), v.encode()) for k, v in raw.items()],
    }
    asyncio.run(app(scope, receive, send))
    return status, read


def _raw_session(settings: Settings) -> dict[str, str]:
    return {k.lower(): v for k, v in sign_in(settings).items()}


def test_upload_without_key_is_never_parsed(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    keyed = settings.model_copy(update={"api_key": SecretStr("test-anahtar")})

    def fail(*_: object, **__: object) -> None:
        raise AssertionError("gövde anahtar ve oturum denetiminden önce ayrıştırıldı")

    monkeypatch.setattr("starlette.requests.MultiPartParser", fail)
    assert _call_raw(create_app(keyed), {}, chunks=20)[0] == 401
    assert _call_raw(create_app(settings), {}, chunks=20)[0] == 401  # giriş yapılmamış
    forged = {"authorization": "Bearer uydurma"}
    assert _call_raw(create_app(settings), forged, chunks=20)[0] == 401


def test_chunked_upload_stops_at_the_limit(settings: Settings) -> None:
    small = settings.model_copy(update={"max_file_bytes": 200_000})
    status, read = _call_raw(create_app(small), _raw_session(small), chunks=1000)
    assert status == 413
    assert read < 10  # kalan yaklaşık 990 parça okunmaz


def test_declared_size_over_limit_is_rejected(settings: Settings) -> None:
    small = settings.model_copy(update={"max_file_bytes": 8})
    headers = {**_raw_session(small), "content-length": "999999"}
    assert _call_raw(create_app(small), headers, chunks=2)[0] == 413


def test_empty_key_in_environment_means_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RANSOMAWARE_API_KEY", "")
    assert Settings(_env_file=None).api_key is None
