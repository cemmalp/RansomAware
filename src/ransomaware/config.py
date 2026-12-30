"""Uygulama ayarları.

Tüm ayarlar ``RANSOMAWARE_`` önekiyle ortam değişkenlerinden veya ``.env`` dosyasından okunur.
Anthropic kimlik bilgileri (``ANTHROPIC_API_KEY``) doğrudan SDK tarafından çözülür.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

Effort = Literal["low", "medium", "high", "xhigh", "max"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="RANSOMAWARE_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,  # "RANSOMAWARE_API_KEY=" boş anahtar değil, ayarsız sayılır
        extra="ignore",
    )

    # --- Dizinler -------------------------------------------------------------
    reports_dir: Path = Path("data/reports")
    evidence_dir: Path = Path("data/processed/evidence")
    quarantine_dir: Path = Path("quarantine")
    model_path: Path = Path("models/ransomaware.joblib")
    # Tuzak dosyaların yer ve özet kaydı; proje klasöründen bağımsız, kullanıcıya özel
    canary_manifest: Path = Path.home() / ".ransomaware" / "canaries.json"

    # Uygulama hesapları, oturumlar ve geçmiş; kullanıcıya özel
    accounts_db: Path = Path.home() / ".ransomaware" / "accounts.db"

    # --- Girdi güvenliği ----------------------------------------------------
    max_file_bytes: int = Field(default=256 * 1024 * 1024, gt=0)
    download_timeout_s: float = Field(default=30.0, gt=0)

    # --- Yapay zekâ ajanları -------------------------------------------------
    worker_model: str = "claude-opus-5-5"
    supervisor_model: str = "claude-opus-5-5"
    worker_effort: Effort = "medium"
    supervisor_effort: Effort = "high"
    max_tokens: int = Field(default=16_000, gt=0)
    max_worker_tool_turns: int = Field(default=8, ge=1)
    max_supervision_rounds: int = Field(default=2, ge=1)
    use_refusal_fallbacks: bool = True
    # Sohbet: kısa, ucuz yanıtlar; konuşma ve soru uzunluğu sınırlı
    chat_model: str = "claude-opus-5-5"
    chat_effort: Effort = "low"
    chat_max_tokens: int = Field(default=4_000, gt=0)
    chat_max_user_messages: int = Field(default=10, ge=1)
    chat_max_message_chars: int = Field(default=600, gt=0)
    # Sohbet için son taranan dosyaların kanıtı (örnek değil, yalnızca JSON); kullanıcıya özel.
    # Geçmişteki dosyalar da sorulabilsin diye sınır, birkaç büyük klasör taramasını kapsar.
    recent_evidence_dir: Path = Path.home() / ".ransomaware" / "recent"
    recent_evidence_limit: int = Field(default=2000, ge=1)

    # --- Dış veri kaynakları -------------------------------------------------
    malwarebazaar_auth_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("MALWAREBAZAAR_AUTH_KEY")
    )
    triage_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("TRIAGE_API_KEY")
    )
    triage_base_url: str = "https://tria.ge/api/v0/"
    virustotal_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("VIRUSTOTAL_API_KEY")
    )
    raw_reports_dir: Path = Path("data/reports/raw")
    samples_dir: Path = Path("samples")

    # --- Bağlantı kontrolü (sanal makine) ------------------------------------
    link_vm_name: str = "RansomAware-Link"
    link_vm_snapshot: str = "hazir"
    link_vm_port: int = Field(default=8770, ge=1, le=65535)

    # --- HTTP API (mobil uygulama) ------------------------------------------
    # Ayarlıysa her istek ``X-API-Key`` başlığıyla gelmelidir. Yerel ağa açmak için zorunludur.
    api_key: SecretStr | None = None

    # --- Karar eşikleri (model olasılığı) ------------------------------------
    safe_threshold: float = Field(default=0.20, ge=0.0, le=1.0)
    high_risk_threshold: float = Field(default=0.80, ge=0.0, le=1.0)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
