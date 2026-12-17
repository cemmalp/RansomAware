"""Mobil API testleri. Yüklenen içerik sentetik baytlardır; gerçek zararlı yazılım kullanılmaz."""

from __future__ import annotations

import hashlib
import stat

import anthropic
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ransomaware.api import create_app
from ransomaware.config import Settings
from ransomaware.dynamic import LocalReportStore
from ransomaware.ingest import SampleResolver
from ransomaware.ml.dataset import EvidenceStore
from ransomaware.pipeline import AnalysisPipeline
from ransomaware.static import StaticAnalyzer
from tests.conftest import make_evidence

PAYLOAD = b"sentetik test icerigi, PE degil"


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

    return TestClient(create_app(settings, factory))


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


def test_upload_is_quarantined_and_never_reported_safe_without_model(settings: Settings) -> None:
    r = _upload(_client(settings))
    assert r.status_code == 200
    body = r.json()
    sha = hashlib.sha256(PAYLOAD).hexdigest()
    assert body["sha256"] == sha
    assert body["file_name"] == "fatura.pdf.exe"  # istemcinin yol parçaları atıldı
    assert body["risk_level"] == "belirsiz"  # model yoksa asla "güvenli" değil
    assert "path" not in r.text and str(settings.quarantine_dir) not in r.text

    stored = settings.quarantine_dir / f"{sha}.sample"
    assert stored.read_bytes() == PAYLOAD
    assert not stored.stat().st_mode & stat.S_IWRITE  # salt okunur
    assert not list(settings.quarantine_dir.glob("*.part"))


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


def test_agent_mode_unavailable_returns_503(settings: Settings) -> None:
    client = _client(settings, agents_fail=True)
    r = client.post("/v1/analyze", params={"mode": "dual"}, files={"file": ("x.exe", PAYLOAD)})
    assert r.status_code == 503
    assert _upload(client).status_code == 200  # model modu yine çalışır
