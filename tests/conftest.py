"""Ortak test yardımcıları. Testler hiçbir zaman gerçek zararlı yazılım kullanmaz."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from ransomaware.accounts import AccountStore
from ransomaware.config import Settings
from ransomaware.domain import (
    DynamicReport,
    Evidence,
    Finding,
    ModelPrediction,
    SampleFile,
    Severity,
    StaticReport,
)

SYSTEM_PE = Path(r"C:\Windows\System32\notepad.exe")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        reports_dir=tmp_path / "reports",
        evidence_dir=tmp_path / "evidence",
        quarantine_dir=tmp_path / "quarantine",
        recent_evidence_dir=tmp_path / "recent",
        canary_manifest=tmp_path / "canaries.json",
        accounts_db=tmp_path / "accounts.db",
        model_path=tmp_path / "model.joblib",
        max_file_bytes=10 * 1024 * 1024,
    )


def sign_in(settings: Settings, name: str = "deneme") -> dict[str, str]:
    """Hesap yoksa oluşturur, giriş yapar ve istek başlığını döndürür."""
    store = AccountStore(settings.accounts_db)
    if name not in dict(store.users()):
        store.add_user(name, "test-parolasi")
    opened = store.login(name, "test-parolasi")
    assert opened is not None
    return {"Authorization": f"Bearer {opened[0]}"}


def make_evidence(
    *,
    probability: float | None = 0.9,
    high_finding: bool = True,
    is_pe: bool = True,
    dynamic: bool = False,
) -> Evidence:
    sha = hashlib.sha256(b"synthetic").hexdigest()
    findings = (
        [
            Finding(
                id="S-recovery_inhibition",
                source="static",
                category="recovery_inhibition",
                severity=Severity.HIGH,
                description="Gölge kopya silme",
                evidence=["vssadmin delete shadows /all /quiet"],
            )
        ]
        if high_finding
        else []
    )
    return Evidence(
        sample=SampleFile(
            path=Path("synthetic.bin"), sha256=sha, size=1024, origin="test", display_name="x.exe"
        ),
        static=StaticReport(sha256=sha, size=1024, entropy=6.1, is_pe=is_pe, findings=findings),
        dynamic=DynamicReport(sha256=sha, source="test") if dynamic else None,
        prediction=(
            ModelPrediction(probability=probability, threshold=0.5, model_name="test")
            if probability is not None
            else None
        ),
    )
