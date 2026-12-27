"""Sohbet isteklerinin sınırları ve asistana iletilmesi."""

from __future__ import annotations

from collections.abc import Callable

import anthropic
from fastapi import HTTPException

from ransomaware.agents import AgentError, LLMConfig, build_client
from ransomaware.agents.chat import ChatAgent, ChatTurn, Verdict
from ransomaware.api.schemas import ChatIn, ChatOut
from ransomaware.config import Settings
from ransomaware.decision import risk_score
from ransomaware.domain import Evidence
from ransomaware.log import get_logger

log = get_logger(__name__)

ChatFactory = Callable[[], ChatAgent]
FindEvidence = Callable[[str], Evidence | None]

_CHAT_FAILED = "Asistan şu an yanıt veremedi. Biraz sonra tekrar deneyin."
_CHAT_OFF = "Sohbet asistanı sunucuda açık değil (Claude API anahtarı ayarlı değil)."


class ChatService:
    def __init__(
        self, settings: Settings, find_evidence: FindEvidence, factory: ChatFactory | None = None
    ) -> None:
        self._s = settings
        self._find_evidence = find_evidence
        self._factory = factory or self._default_agent
        self._agent: ChatAgent | None = None

    def reply(self, body: ChatIn) -> ChatOut:
        asked = self._check_limits(body)
        evidence = self._find_evidence(body.sha256)
        if evidence is None:
            raise HTTPException(404, "Bu dosyanın kaydı yok; sormak için dosyayı yeniden tarayın.")
        agent = self._get_agent()
        verdict = Verdict(
            body.risk_level, body.explanation, score=risk_score(body.risk_level, evidence)
        )
        try:
            answer = agent.reply(
                evidence, verdict, [ChatTurn(m.role, m.content) for m in body.messages]
            )
        except AgentError as exc:
            log.warning("Sohbet yanıtı alınamadı: %s", exc)
            raise HTTPException(502, _CHAT_FAILED) from exc
        return ChatOut(answer=answer, remaining_questions=self._s.chat_max_user_messages - asked)

    def _check_limits(self, body: ChatIn) -> int:
        """Ücretli API'ye gitmeden önce konuşmayı denetler; sorulan soru sayısını döndürür."""
        if body.messages[-1].role != "user":
            raise HTTPException(422, "Son mesaj kullanıcıdan gelmeli.")
        questions = [m.content for m in body.messages if m.role == "user"]
        if len(questions) > self._s.chat_max_user_messages:
            raise HTTPException(
                429, f"Bu dosya için en fazla {self._s.chat_max_user_messages} soru sorulabilir."
            )
        if any(len(q) > self._s.chat_max_message_chars for q in questions):
            raise HTTPException(
                422, f"Soru en fazla {self._s.chat_max_message_chars} karakter olabilir."
            )
        return len(questions)

    def _get_agent(self) -> ChatAgent:
        if self._agent is None:
            try:
                self._agent = self._factory()
            except anthropic.AnthropicError as exc:
                log.warning("Sohbet asistanı kurulamadı: %s", exc)
                raise HTTPException(503, _CHAT_OFF) from exc
        return self._agent

    def _default_agent(self) -> ChatAgent:
        cfg = LLMConfig(
            model=self._s.chat_model,
            effort=self._s.chat_effort,
            max_tokens=self._s.chat_max_tokens,
            use_fallbacks=self._s.use_refusal_fallbacks,
        )
        return ChatAgent(build_client(), cfg)
