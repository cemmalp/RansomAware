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

FALLBACK_BETA = "server-side-fallback-2026-07-01"

T = TypeVar("T", bound=BaseModel)


class AgentError(RuntimeError):
    """Ajan analizi tamamlanamadı."""


class AgentRefusalError(AgentError):
    pass


class AgentOutputError(AgentError):
    pass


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

    response: BetaMessage = client.beta.messages.create(**kwargs)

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
