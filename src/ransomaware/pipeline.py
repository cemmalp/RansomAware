"""Analiz hattı: girdi → statik/dinamik kanıt → model → ajanlar → karar kuralları → sonuç.

Üç çalışma modu deneylerde karşılaştırılır:
* ``model``  : yalnızca makine öğrenmesi modeli (taban çizgisi)
* ``single`` : yalnızca Worker
* ``dual``   : Worker + Supervisor (önerilen yöntem)
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from pathlib import Path

import anthropic

from ransomaware.agents import (
    AgentError,
    LLMConfig,
    SupervisorAgent,
    WorkerAgent,
    build_client,
)
from ransomaware.archive import ArchiveInspector
from ransomaware.config import Settings
from ransomaware.decision import apply_guardrails, baseline_level, format_policy, model_policy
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
from ransomaware.explanations import CORRECTED, DEFAULT_UNCERTAIN, format_explanation
from ransomaware.features import vectorize
from ransomaware.ingest import SampleResolver
from ransomaware.log import get_logger
from ransomaware.ml import ModelPredictor
from ransomaware.static import StaticAnalyzer
from ransomaware.static.formats import is_zip_archive

log = get_logger(__name__)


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
            client = client or build_client()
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

    def collect_evidence(self, target: str) -> Evidence:
        return self.collect_evidence_for(self._resolver.resolve(target))

    def collect_evidence_for(self, sample: SampleFile) -> Evidence:
        """Önceden çözümlenmiş (ör. API'ye yüklenmiş) bir dosyanın kanıtını toplar."""
        static = self._analyzer.analyze(sample.path, sample.sha256, sample.display_name)
        dynamic = self._reports.get(sample.sha256)
        evidence = self.with_prediction(Evidence(sample=sample, static=static, dynamic=dynamic))
        if not is_zip_archive(static.file_format):
            return evidence
        inspector = ArchiveInspector(self._judge_member, lambda e: baseline_level(e, self._s))
        return evidence.model_copy(update={"archive": inspector.inspect(sample.path.read_bytes())})

    def adopt(self, evidence: Evidence) -> Evidence:
        """Sanal makinede çıkarılmış kanıtı bu bilgisayarın raporu ve modeliyle tamamlar."""
        dynamic = self._reports.get(evidence.sample.sha256)
        return self.with_prediction(
            evidence.model_copy(update={"dynamic": dynamic, "prediction": None})
        )

    def _judge_member(self, data: bytes, name: str) -> Evidence:
        """Arşivden bellekte okunan bir dosyanın kanıtı; diske yazılmaz."""
        sha = hashlib.sha256(data).hexdigest()
        sample = SampleFile(
            path=Path(name), sha256=sha, size=len(data), origin="archive", display_name=name
        )
        static = self._analyzer.analyze_bytes(data, sha, name)
        # Arşivde çok sayıda dosya olabilir; üyeler için açıklama (SHAP) hesaplanmaz.
        return self.with_prediction(
            Evidence(sample=sample, static=static, dynamic=self._reports.get(sha)), explain=False
        )

    def with_prediction(self, evidence: Evidence, *, explain: bool = True) -> Evidence:
        # Model yalnızca PE dosyalarıyla eğitildi; başka biçimlere verdiği olasılık anlamsızdır.
        if self._predictor is None or not evidence.static.is_pe:
            return evidence
        features = vectorize(evidence.static, evidence.dynamic)
        prediction = self._predictor.predict(features, explain=explain)
        return evidence.model_copy(update={"prediction": prediction})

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
            d = _Decision(RiskLevel.UNCERTAIN, DEFAULT_UNCERTAIN, notes=[f"Ajan hatası: {exc}"])

        final, guard_notes = apply_guardrails(d.proposed, evidence, self._s)
        notes = [*d.notes, *guard_notes]
        explanation = d.explanation
        if final is not d.proposed:
            notes.insert(
                0, f"Önerilen '{d.proposed.label_tr}' kararı '{final.label_tr}' olarak düzeltildi."
            )
            # Yalnızca modelle verilen açıklama bir seviye söylemez; olasılığı anlatır.
            if d.worker is not None or final is RiskLevel.UNCERTAIN:
                explanation = CORRECTED.get(final, DEFAULT_UNCERTAIN)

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
        if not evidence.static.is_pe:
            level = format_policy(evidence)
            return _Decision(level, format_explanation(evidence, level))
        pred = evidence.prediction
        level = model_policy(pred, self._s)
        if pred is None:
            return _Decision(level, DEFAULT_UNCERTAIN, notes=["Model yüklü değil."])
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
        # Supervisor'ın metni kendi seviyesini anlatır; sonuç başkaysa kullanılmaz.
        matches = review is not None and review.risk_level is RiskLevel.UNCERTAIN
        return _Decision(
            RiskLevel.UNCERTAIN,
            review.user_explanation if review and matches else DEFAULT_UNCERTAIN,
            w,
            review,
            rounds=rnd,
            notes=[f"Supervisor sonucu onaylamadı: {issues}"],
        )
