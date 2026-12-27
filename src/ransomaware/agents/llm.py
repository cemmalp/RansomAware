"""Claude API çağrıları için ortak katman.

* Sunucu tarafı yedek model (refusal fallback) varsayılan olarak açıktır: zararlı
  yazılım analizi güvenlik sınıflandırıcılarını tetikleyebilir; reddedilen istek
  aynı çağrı içinde sunucunun varsayılan yedek modeliyle yeniden çalıştırılır.
* Zincirin tamamı reddederse ``AgentRefusalError`` fırlatılır; analiz hattı bu
  durumda sonucu "belirsiz" olarak bildirir.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from typing import Any, TypeVar

import anthropic
from anthropic.types.beta import BetaMessage
from pydantic import BaseModel, ValidationError

from ransomaware.config import Effort
from ransomaware.log import get_logger

log = get_logger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"

T = TypeVar("T", bound=BaseModel)


class AgentError(RuntimeError):
    """Ajan analizi tamamlanamadı."""


class AgentRefusalError(AgentError):
    pass


class AgentOutputError(AgentError):
    pass


def build_client() -> anthropic.Anthropic:
    """İstemciyi kurar; kimlik bilgisi yoksa ilk istekte değil, burada hata verir.

    SDK anahtarsız kurulabilir ve ancak istek anında ``TypeError`` fırlatır.
    """
    client = anthropic.Anthropic()
    if not (client.api_key or client.auth_token or client.credentials):
        raise anthropic.AnthropicError("Claude API anahtarı ayarlı değil (ANTHROPIC_API_KEY).")
    return client


# Milyon token başına dolar: girdi, önbelleğe yazma (5 dk), önbellekten okuma, çıktı.
# Kaynak: Anthropic fiyat listesi (Aralık 2026). Tabloda olmayan model bu fiyatla hesaplanır.
PRICES_PER_MTOK: dict[str, tuple[float, float, float, float]] = {
    "claude-opus-5-5": (4.00, 5.00, 0.20, 20.00),
}
_DEFAULT_PRICE = PRICES_PER_MTOK["claude-opus-5-5"]


@dataclass(frozen=True, slots=True)
class UsageTotals:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0

    def __sub__(self, other: UsageTotals) -> UsageTotals:
        return UsageTotals(
            self.calls - other.calls,
            self.input_tokens - other.input_tokens,
            self.output_tokens - other.output_tokens,
            self.cost_usd - other.cost_usd,
        )


class UsageMeter:
    """Bu süreçte yapılan tüm Claude API çağrılarının token ve tahmini dolar toplamı."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._totals = UsageTotals()

    def add(self, model: str, usage: Any) -> None:
        p_in, p_write, p_read, p_out = PRICES_PER_MTOK.get(model, _DEFAULT_PRICE)
        fresh = usage.input_tokens
        write = usage.cache_creation_input_tokens or 0
        read = usage.cache_read_input_tokens or 0
        cost = (fresh * p_in + write * p_write + read * p_read + usage.output_tokens * p_out) / 1e6
        with self._lock:
            t = self._totals
            self._totals = UsageTotals(
                t.calls + 1,
                t.input_tokens + fresh + write + read,
                t.output_tokens + usage.output_tokens,
                t.cost_usd + cost,
            )

    def snapshot(self) -> UsageTotals:
        with self._lock:
            return self._totals


METER = UsageMeter()


@dataclass(frozen=True, slots=True)
class LLMConfig:
    model: str
    effort: Effort
    max_tokens: int
    use_fallbacks: bool = True


def create_message(
    client: anthropic.Anthropic,
    cfg: LLMConfig,
    *,
    system: str,
    messages: list[Any],
    tools: list[dict[str, Any]] | None = None,
    schema: dict[str, Any] | None = None,
) -> BetaMessage:
    output_config: dict[str, Any] = {"effort": cfg.effort}
    if schema is not None:
        output_config["format"] = {"type": "json_schema", "schema": schema}

    kwargs: dict[str, Any] = {
        "model": cfg.model,
        "max_tokens": cfg.max_tokens,
        "system": system,
        "messages": messages,
        "output_config": output_config,
        "cache_control": {"type": "ephemeral"},
    }
    if tools:
        kwargs["tools"] = tools
    if cfg.use_fallbacks:
        kwargs["betas"] = [FALLBACK_BETA]
        kwargs["fallbacks"] = "default"

    try:
        response: BetaMessage = client.beta.messages.create(**kwargs)
    except anthropic.AnthropicError as exc:
        # Ağ, kota veya yetki hatası analizi çökertmez; sonuç "belirsiz" olur. Hata metni
        # istemciye döndüğü için yalnızca türü yazılır.
        raise AgentError(f"Claude API isteği başarısız ({type(exc).__name__}).") from exc

    usage = response.usage
    METER.add(response.model, usage)
    log.info(
        "Claude API %s: girdi=%d önbellek_yazma=%d önbellek_okuma=%d çıktı=%d token",
        response.model,
        usage.input_tokens,
        usage.cache_creation_input_tokens or 0,
        usage.cache_read_input_tokens or 0,
        usage.output_tokens,
    )

    if response.stop_reason == "refusal":
        # Kütüphanenin yeni sürümlerinde bu alan her durum için ayrı türdedir
        category = getattr(response.stop_details, "category", None)
        raise AgentRefusalError(f"Model isteği reddetti (kategori: {category}).")
    if response.stop_reason in ("max_tokens", "model_context_window_exceeded"):
        raise AgentOutputError(f"Yanıt yarıda kesildi ({response.stop_reason}).")
    return response


def final_text(response: BetaMessage) -> str:
    texts = [b.text for b in response.content if b.type == "text"]
    if not texts:
        raise AgentOutputError("Yanıtta metin bloğu yok.")
    return texts[-1]


def parse_output(response: BetaMessage, model: type[T], **overrides: Any) -> T:
    try:
        data = json.loads(final_text(response))
        if not isinstance(data, dict):
            raise AgentOutputError("Yanıt JSON nesnesi değil.")
        data.update(overrides)
        return model.model_validate(data)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise AgentOutputError(f"Yapılandırılmış çıktı doğrulanamadı: {exc}") from exc
