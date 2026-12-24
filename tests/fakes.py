"""Claude API için senaryolu sahte istemci (ağ çağrısı yapmaz)."""

from __future__ import annotations

import json
from collections import deque
from types import SimpleNamespace
from typing import Any

_USAGE = SimpleNamespace(
    input_tokens=100,
    cache_creation_input_tokens=None,
    cache_read_input_tokens=50,
    output_tokens=20,
)


def text_response(payload: dict[str, Any]) -> SimpleNamespace:
    return SimpleNamespace(
        model="sahte-model",
        usage=_USAGE,
        stop_reason="end_turn",
        stop_details=None,
        content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text=json.dumps(payload)),
        ],
    )


def tool_response(*calls: tuple[str, dict[str, Any]]) -> SimpleNamespace:
    return SimpleNamespace(
        model="sahte-model",
        usage=_USAGE,
        stop_reason="tool_use",
        stop_details=None,
        content=[
            SimpleNamespace(type="tool_use", id=f"toolu_{i}", name=name, input=args)
            for i, (name, args) in enumerate(calls)
        ],
    )


def refusal_response() -> SimpleNamespace:
    return SimpleNamespace(
        model="sahte-model",
        usage=_USAGE,
        stop_reason="refusal",
        stop_details=SimpleNamespace(category="cyber", explanation=""),
        content=[],
    )


class FakeClient:
    def __init__(self, *responses: SimpleNamespace) -> None:
        self._queue = deque(responses)
        self.calls: list[dict[str, Any]] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs: Any) -> SimpleNamespace:
        # Mesaj listesi sonraki turlarda değiştiği için anlık kopyasını sakla
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        if not self._queue:
            raise AssertionError("Beklenenden fazla API çağrısı")
        return self._queue.popleft()


def worker_payload(risk: str = "yuksek_risk", ids: list[str] | None = None) -> dict[str, Any]:
    return {
        "risk_level": risk,
        "confidence": 0.9,
        "summary": "Dosya fidye yazılımı davranışları gösteriyor.",
        "key_finding_ids": ids if ids is not None else ["S-recovery_inhibition"],
        "reasoning": "S-recovery_inhibition ve yüksek model olasılığı.",
    }


def supervisor_payload(
    *, approved: bool = True, risk: str = "yuksek_risk", more: bool = False, feedback: str = ""
) -> dict[str, Any]:
    return {
        "approved": approved,
        "risk_level": risk,
        "needs_more_investigation": more,
        "issues": [] if approved else ["Kanıt yetersiz"],
        "feedback_for_worker": feedback,
        "user_explanation": "Bu dosyayı çalıştırmayın.",
    }
