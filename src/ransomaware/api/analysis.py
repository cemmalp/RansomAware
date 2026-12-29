"""Dosya ve özet değeriyle analiz isteklerinin işlenmesi."""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

import anthropic
from fastapi import HTTPException

from ransomaware.api.schemas import AnalysisOut
from ransomaware.config import Settings
from ransomaware.domain import AnalysisMode, AnalysisResult, Evidence
from ransomaware.evidence_store import EvidenceStore
from ransomaware.ingest import SampleResolver, SourceError
from ransomaware.log import get_logger
from ransomaware.pipeline import AnalysisPipeline

log = get_logger(__name__)

_AGENTS_OFF = "Yapay zekâ ajanları sunucuda açık değil; sonuç model ve teknik inceleme ile verildi."

PipelineFactory = Callable[[bool], AnalysisPipeline]
"""``with_agents`` alır, hazır bir analiz hattı döndürür."""


class AnalysisService:
    def __init__(self, settings: Settings, factory: PipelineFactory | None = None) -> None:
        self._s = settings
        self._factory = factory or (
            lambda with_agents: AnalysisPipeline.from_settings(settings, with_agents=with_agents)
        )
        self._pipelines: dict[bool, AnalysisPipeline] = {}
        self._known = EvidenceStore(settings.evidence_dir)
        self._recent = EvidenceStore(settings.recent_evidence_dir)

    def analyze_upload(self, stream: BinaryIO, file_name: str, mode: AnalysisMode) -> AnalysisOut:
        """Yüklenen dosyayı inceler; sunucudaki kopya analiz bitince silinir."""
        pipeline, effective, notes = self._pipeline_for(mode)
        self._s.quarantine_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            dir=self._s.quarantine_dir, prefix="upload-", ignore_cleanup_errors=True
        ) as tmp:
            resolver = SampleResolver(Path(tmp), max_bytes=self._s.max_file_bytes)
            try:
                sample = resolver.from_stream(stream, display_name=file_name, origin="api-upload")
            except SourceError as exc:
                raise HTTPException(413, str(exc)) from exc
            result = pipeline.decide(pipeline.collect_evidence_for(sample), effective)
        self._remember(result.evidence)
        return _respond(result, mode, notes)

    def analyze_hash(self, sha256: str, mode: AnalysisMode) -> AnalysisOut:
        evidence = self._known.get(sha256.lower())
        if evidence is None:
            # Kayıt yokluğu "güvenli" anlamına gelmez; istemci dosyayı yüklemelidir.
            raise HTTPException(404, "Bu özet değeri için kayıt yok; dosyayı yükleyerek inceleyin.")
        pipeline, effective, notes = self._pipeline_for(mode)
        result = pipeline.decide(pipeline.with_prediction(evidence), effective)
        return _respond(result, mode, notes)

    def analyze_evidence(self, evidence: Evidence, mode: AnalysisMode) -> AnalysisOut:
        """Sanal makinede incelenmiş dosyanın kararını verir; dosya bu bilgisayarda yoktur."""
        pipeline, effective, notes = self._pipeline_for(mode)
        result = pipeline.decide(pipeline.adopt(evidence), effective)
        self._remember(result.evidence)
        return _respond(result, mode, notes)

    def find_evidence(self, sha256: str) -> Evidence | None:
        """Önce son taranan dosyalara, sonra kalıcı kanıt deposuna bakar."""
        sha = sha256.lower()
        return self._recent.get(sha) or self._known.get(sha)

    def local_pipeline(self) -> AnalysisPipeline:
        """Ajansız analiz hattı; model yalnızca bir kez yüklenir."""
        return self._pipeline_for(AnalysisMode.MODEL_ONLY)[0]

    def _pipeline_for(self, mode: AnalysisMode) -> tuple[AnalysisPipeline, AnalysisMode, list[str]]:
        """Ajanlar kullanılamıyorsa ayrıntılı tarama model ve teknik incelemeyle sürer."""
        with_agents = mode is not AnalysisMode.MODEL_ONLY
        if with_agents not in self._pipelines:
            try:
                self._pipelines[with_agents] = self._factory(with_agents)
            except anthropic.AnthropicError as exc:
                log.warning("Ajanlı analiz hattı kurulamadı: %s", exc)
                pipeline, fallback, _ = self._pipeline_for(AnalysisMode.MODEL_ONLY)
                return pipeline, fallback, [_AGENTS_OFF]
        return self._pipelines[with_agents], mode, []

    def _remember(self, evidence: Evidence) -> None:
        """Sohbet için kanıtı saklar; saklanamaması analiz sonucunu bozmaz."""
        try:
            self._recent.put(evidence)
            self._recent.prune(self._s.recent_evidence_limit)
        except OSError as exc:
            log.warning("Sohbet kanıtı saklanamadı: %s", type(exc).__name__)


def _respond(result: AnalysisResult, requested: AnalysisMode, notes: list[str]) -> AnalysisOut:
    detailed = requested is not AnalysisMode.MODEL_ONLY
    return AnalysisOut.from_result(result, detailed=detailed, extra_notes=notes)
