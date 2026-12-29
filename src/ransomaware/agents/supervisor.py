"""Supervisor ajanı: Worker'ın değerlendirmesini kanıtlara karşı denetler."""

from __future__ import annotations

import anthropic

from ransomaware.agents.evidence_view import evidence_digest, wrap_agent_message
from ransomaware.agents.llm import LLMConfig, create_message, parse_output
from ransomaware.agents.prompts import SUPERVISOR_SCHEMA, SUPERVISOR_SYSTEM
from ransomaware.domain import Evidence, SupervisorReview, WorkerAssessment
from ransomaware.log import get_logger

log = get_logger(__name__)


class SupervisorAgent:
    def __init__(self, client: anthropic.Anthropic, cfg: LLMConfig) -> None:
        self._client = client
        self._cfg = cfg

    def review(self, evidence: Evidence, assessment: WorkerAssessment) -> SupervisorReview:
        known_ids = {f.id for f in evidence.findings}
        unknown = [i for i in assessment.key_finding_ids if i not in known_ids]

        prompt = "\n\n".join(
            [
                "Evidence:",
                evidence_digest(evidence),
                "Worker's assessment:",
                wrap_agent_message(assessment.model_dump_json(indent=2)),
                (
                    "Automatic check: these cited ids do not exist in the evidence:\n"
                    + wrap_agent_message(unknown)
                    if unknown
                    else "Automatic check: all cited finding ids exist."
                ),
            ]
        )
        response = create_message(
            self._client,
            self._cfg,
            system=SUPERVISOR_SYSTEM,
            messages=[{"role": "user", "content": prompt}],
            schema=SUPERVISOR_SCHEMA,
        )
        review = parse_output(response, SupervisorReview)
        log.info(
            "Supervisor: onay=%s risk=%s ek_inceleme=%s",
            review.approved,
            review.risk_level,
            review.needs_more_investigation,
        )
        return review
