"""Claude API çağrıları için ortak katman.

* Sunucu tarafı yedek model (refusal fallback) varsayılan olarak açıktır: zararlı
  yazılım analizi güvenlik sınıflandırıcılarını tetikleyebilir; reddedilen istek
  aynı çağrı içinde sunucunun varsayılan yedek modeliyle yeniden çalıştırılır.
* Zincirin tamamı reddederse ``AgentRefusalError`` fırlatılır; analiz hattı bu
  durumda sonucu "belirsiz" olarak bildirir.
"""

from __future__ import annotations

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
    log.info(
        "Claude API %s: girdi=%d önbellek_yazma=%d önbellek_okuma=%d çıktı=%d token",
        response.model,
        usage.input_tokens,
        usage.cache_creation_input_tokens or 0,
        usage.cache_read_input_tokens or 0,
        usage.output_tokens,
    )

    if response.stop_reason == "refusal":
        category = response.stop_details.category if response.stop_details else None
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
    import json

    try:
        data = json.loads(final_text(response))
        if not isinstance(data, dict):
            raise AgentOutputError("Yanıt JSON nesnesi değil.")
        data.update(overrides)
        return model.model_validate(data)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise AgentOutputError(f"Yapılandırılmış çıktı doğrulanamadı: {exc}") from exc
