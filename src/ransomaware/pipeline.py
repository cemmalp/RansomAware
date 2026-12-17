"""Analiz hattı: girdi → statik/dinamik kanıt → model → ajanlar → karar kuralları → sonuç.

Üç çalışma modu deneylerde karşılaştırılır:
* ``model``  : yalnızca makine öğrenmesi modeli (taban çizgisi)
* ``single`` : yalnızca Worker
* ``dual``   : Worker + Supervisor (önerilen yöntem)
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import anthropic

from ransomaware.agents import (
    AgentError,
    LLMConfig,
    SupervisorAgent,
    WorkerAgent,
)
from ransomaware.config import Settings
from ransomaware.decision import apply_guardrails, model_policy
from ransomaware.domain import (
    AnalysisMode,
    AnalysisResult,
    Evidence,
    RiskLevel,
    SampleFile,
    SupervisorReview,
    WorkerAssessment,
)
from ransomaware.dynamic import DynamicReportProvider, LocalReportStore
from ransomaware.features import vectorize
from ransomaware.ingest import SampleResolver
from ransomaware.log import get_logger
from ransomaware.ml import ModelPredictor
from ransomaware.static import StaticAnalyzer

log = get_logger(__name__)

_DEFAULT_UNCERTAIN = (
    "Bu dosya hakkında güvenilir bir karar verecek kadar kanıt bulunamadı. "
    "Kaynağından emin değilseniz dosyayı çalıştırmayın."
)


@dataclass
class _Decision:
    proposed: RiskLevel
    explanation: str
    worker: WorkerAssessment | None = None
    supervisor: SupervisorReview | None = None
    rounds: int = 0
    notes: list[str] = field(default_factory=list)


class AnalysisPipeline:
    def __init__(
        self,
        settings: Settings,
        *,
        resolver: SampleResolver,
        analyzer: StaticAnalyzer,
        reports: DynamicReportProvider,
        predictor: ModelPredictor | None = None,
        worker: WorkerAgent | None = None,
        supervisor: SupervisorAgent | None = None,
    ) -> None:
        self._s = settings
        self._resolver = resolver
        self._analyzer = analyzer
        self._reports = reports
        self._predictor = predictor
        self._worker = worker
        self._supervisor = supervisor

    # ------------------------------------------------------------------ kurulum

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        with_agents: bool = True,
        client: anthropic.Anthropic | None = None,
    ) -> AnalysisPipeline:
        predictor = (
            ModelPredictor.load(settings.model_path) if settings.model_path.is_file() else None
        )
        if predictor is None:
            log.warning(
                "Model dosyası bulunamadı (%s); model sonucu olmadan devam.", settings.model_path
            )

        worker = supervisor = None
        if with_agents:
            client = client or anthropic.Anthropic()
            worker = WorkerAgent(
                client,
                LLMConfig(
                    model=settings.worker_model,
                    effort=settings.worker_effort,
                    max_tokens=settings.max_tokens,
                    use_fallbacks=settings.use_refusal_fallbacks,
                ),
                max_tool_turns=settings.max_worker_tool_turns,
            )
            supervisor = SupervisorAgent(
                client,
                LLMConfig(
                    model=settings.supervisor_model,
                    effort=settings.supervisor_effort,
                    max_tokens=settings.max_tokens,
                    use_fallbacks=settings.use_refusal_fallbacks,
                ),
            )

        return cls(
            settings,
            resolver=SampleResolver(
                settings.quarantine_dir,
                max_bytes=settings.max_file_bytes,
                timeout_s=settings.download_timeout_s,
            ),
            analyzer=StaticAnalyzer(),
            reports=LocalReportStore(settings.reports_dir),
            predictor=predictor,
            worker=worker,
            supervisor=supervisor,
        )

    # ------------------------------------------------------------------ kanıt

    @property
    def resolver(self) -> SampleResolver:
        return self._resolver

    def collect_evidence(self, target: str) -> Evidence:
        return self.collect_evidence_for(self._resolver.resolve(target))

    def collect_evidence_for(self, sample: SampleFile) -> Evidence:
        """Önceden çözümlenmiş (ör. API'ye yüklenmiş) bir dosyanın kanıtını toplar."""
        static = self._analyzer.analyze(sample.path, sample.sha256)
        dynamic = self._reports.get(sample.sha256)
        return self.with_prediction(Evidence(sample=sample, static=static, dynamic=dynamic))

    def with_prediction(self, evidence: Evidence) -> Evidence:
        if self._predictor is None:
            return evidence
        features = vectorize(evidence.static, evidence.dynamic)
        return evidence.model_copy(update={"prediction": self._predictor.predict(features)})

    # ------------------------------------------------------------------ karar

    def analyze(self, target: str, mode: AnalysisMode = AnalysisMode.DUAL_AGENT) -> AnalysisResult:
        return self.decide(self.collect_evidence(target), mode)

    def decide(self, evidence: Evidence, mode: AnalysisMode) -> AnalysisResult:
        start = time.perf_counter()
        try:
            match mode:
                case AnalysisMode.MODEL_ONLY:
                    d = self._model_only(evidence)
                case AnalysisMode.SINGLE_AGENT:
                    d = self._single(evidence)
                case AnalysisMode.DUAL_AGENT:
                    d = self._dual(evidence)
        except AgentError as exc:
            log.warning("Ajan analizi başarısız: %s", exc)
            d = _Decision(RiskLevel.UNCERTAIN, _DEFAULT_UNCERTAIN, notes=[f"Ajan hatası: {exc}"])

        final, guard_notes = apply_guardrails(d.proposed, evidence, self._s)
        notes = [*d.notes, *guard_notes]
        explanation = d.explanation
        if final is not d.proposed:
            notes.insert(
                0, f"Önerilen '{d.proposed.label_tr}' kararı '{final.label_tr}' olarak düzeltildi."
            )
            explanation = _DEFAULT_UNCERTAIN

        return AnalysisResult(
            evidence=evidence,
            mode=mode,
            risk_level=final,
            explanation=explanation,
            worker=d.worker,
            supervisor=d.supervisor,
            rounds=d.rounds,
            notes=notes,
            duration_s=round(time.perf_counter() - start, 3),
        )

    def _model_only(self, evidence: Evidence) -> _Decision:
        level = model_policy(evidence.prediction, self._s)
        pred = evidence.prediction
        if pred is None:
            return _Decision(level, _DEFAULT_UNCERTAIN, notes=["Model yüklü değil."])
        text = (
            f"Model bu dosyanın fidye yazılımı olma olasılığını %{pred.probability * 100:.0f} "
            f"olarak hesapladı; {len(evidence.findings)} teknik bulgu kaydedildi."
        )
        return _Decision(level, text)

    def _require_worker(self) -> WorkerAgent:
        if self._worker is None:
            raise AgentError("Worker ajanı yapılandırılmamış.")
        return self._worker

    def _single(self, evidence: Evidence) -> _Decision:
        w = self._require_worker().assess(evidence)
        return _Decision(w.risk_level, w.summary, worker=w, rounds=1)

    def _dual(self, evidence: Evidence) -> _Decision:
        worker = self._require_worker()
        if self._supervisor is None:
            raise AgentError("Supervisor ajanı yapılandırılmamış.")

        feedback: str | None = None
        w: WorkerAssessment | None = None
        review: SupervisorReview | None = None
        for rnd in range(1, self._s.max_supervision_rounds + 1):
            w = worker.assess(evidence, feedback)
            review = self._supervisor.review(evidence, w)
            if review.approved:
                return _Decision(review.risk_level, review.user_explanation, w, review, rounds=rnd)
            if not review.needs_more_investigation:
                break
            feedback = review.feedback_for_worker

        issues = "; ".join(review.issues) if review and review.issues else "uzlaşı sağlanamadı"
        return _Decision(
            RiskLevel.UNCERTAIN,
            review.user_explanation if review else _DEFAULT_UNCERTAIN,
            w,
            review,
            rounds=rnd,
            notes=[f"Supervisor sonucu onaylamadı: {issues}"],
        )
