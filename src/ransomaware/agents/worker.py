"""Worker ajanı: araçlarla kanıt toplayıp ilk risk değerlendirmesini üretir.

Döngü elle yazılmıştır (SDK'nın beta tool runner'ı yerine): deneylerde tur sayısı
üst sınırının kesin uygulanması ve her turun izlenebilmesi gerekir.
"""

from __future__ import annotations

import json
from typing import Any

import anthropic

from ransomaware.agents.evidence_view import (
    TOOL_DEFINITIONS,
    EvidenceTools,
    wrap_agent_message,
    wrap_untrusted,
)
from ransomaware.agents.llm import AgentError, LLMConfig, create_message, parse_output
from ransomaware.agents.prompts import WORKER_SCHEMA, WORKER_SYSTEM
from ransomaware.domain import Evidence, WorkerAssessment
from ransomaware.log import get_logger

log = get_logger(__name__)


class AgentLoopLimitError(AgentError):
    pass


class WorkerAgent:
    def __init__(self, client: anthropic.Anthropic, cfg: LLMConfig, *, max_tool_turns: int) -> None:
        self._client = client
        self._cfg = cfg
        self._max_turns = max_tool_turns

    def assess(self, evidence: Evidence, feedback: str | None = None) -> WorkerAssessment:
        tools = EvidenceTools(evidence)
        messages: list[Any] = [{"role": "user", "content": _initial_prompt(evidence, feedback)}]

        for turn in range(1, self._max_turns + 1):
            response = create_message(
                self._client,
                self._cfg,
                system=WORKER_SYSTEM,
                messages=messages,
                tools=TOOL_DEFINITIONS,
                schema=WORKER_SCHEMA,
            )
            messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason != "tool_use":
                assessment = parse_output(response, WorkerAssessment, **_clamp(response))
                log.info("Worker %d turda karar verdi: %s", turn, assessment.risk_level)
                return assessment

            results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                args = block.input if isinstance(block.input, dict) else {}
                content, is_error = tools.run(block.name, args)
                log.debug("Worker aracı %s(%s)", block.name, args)
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": content,
                        "is_error": is_error,
                    }
                )
            messages.append({"role": "user", "content": results})

        raise AgentLoopLimitError(f"Worker {self._max_turns} turda karara varamadı.")


def _initial_prompt(evidence: Evidence, feedback: str | None) -> str:
    parts = [
        "Assess whether the following file is ransomware.",
        f"SHA-256: {evidence.sample.sha256}",
        f"Size: {evidence.sample.size} bytes",
        "File name as provided by the user (untrusted):",
        wrap_untrusted(evidence.sample.display_name),
    ]
    if feedback:
        parts += [
            "",
            "The Supervisor reviewed your previous assessment and raised these points:",
            wrap_agent_message(feedback),
        ]
    return "\n".join(parts)


def _clamp(response: Any) -> dict[str, Any]:
    """Model güven değerini [0, 1] aralığına sıkıştırır (şema sınır desteklemiyor)."""
    try:
        text = next(b.text for b in reversed(response.content) if b.type == "text")
        conf = float(json.loads(text).get("confidence", 0.0))
    except (StopIteration, ValueError, AttributeError, TypeError):
        return {}
    return {"confidence": min(1.0, max(0.0, conf))}
