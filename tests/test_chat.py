"""Sohbet ajanının istem ve mesaj kurgusu. Claude API'ye istek atılmaz."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from ransomaware.agents.chat import CHAT_SYSTEM, ChatAgent, ChatTurn, Verdict
from ransomaware.agents.llm import LLMConfig
from ransomaware.domain import RiskLevel
from tests.conftest import make_evidence


class _Messages:
    def __init__(self) -> None:
        self.kwargs: dict[str, Any] = {}

    def create(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        usage = SimpleNamespace(
            input_tokens=10,
            output_tokens=5,
            cache_creation_input_tokens=0,
            cache_read_input_tokens=0,
        )
        return SimpleNamespace(
            model="claude-opus-5-5",
            usage=usage,
            stop_reason="end_turn",
            content=[SimpleNamespace(type="text", text="  Dosyayı açmayın.  ")],
        )


def _agent() -> tuple[ChatAgent, _Messages]:
    messages = _Messages()
    client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
    cfg = LLMConfig(model="claude-opus-5-5", effort="low", max_tokens=1000)
    return ChatAgent(client, cfg), messages  # type: ignore[arg-type]


def test_reply_sends_evidence_as_untrusted_data() -> None:
    agent, api = _agent()
    verdict = Verdict(RiskLevel.HIGH_RISK, "Yedekleri siliyor.", score=93)
    answer = agent.reply(make_evidence(), verdict, [ChatTurn("user", "Ne yapmalıyım?")])

    assert answer == "Dosyayı açmayın."
    assert api.kwargs["system"] == CHAT_SYSTEM
    assert "tools" not in api.kwargs  # asistanın aracı yok
    first, _, last = api.kwargs["messages"]
    assert "<untrusted_evidence>" in first["content"]
    assert "yuksek_risk" in first["content"]
    assert "93/100" in first["content"]
    assert last == {"role": "user", "content": "Ne yapmalıyım?"}


def test_reply_requires_user_turn_last() -> None:
    agent, _ = _agent()
    verdict = Verdict(RiskLevel.SAFE, "x")
    with pytest.raises(ValueError, match="kullanıcıdan"):
        agent.reply(make_evidence(), verdict, [ChatTurn("assistant", "merhaba")])
