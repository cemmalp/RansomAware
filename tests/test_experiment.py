"""Deney düzeni: maliyet ölçümü, bütçe sınırı ve örnek seçimi. Gerçek API çağrısı yapılmaz."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from ransomaware.agents.llm import METER, UsageMeter
from ransomaware.domain import AnalysisMode, AnalysisResult, Evidence, RiskLevel
from ransomaware.evidence_store import EvidenceStore
from ransomaware.experiment import run_experiment, select_sample, summarize
from ransomaware.ml.dataset import DatasetRecord
from tests.conftest import make_evidence


def _usage(inp: int = 0, write: int = 0, read: int = 0, out: int = 0) -> SimpleNamespace:
    return SimpleNamespace(
        input_tokens=inp,
        cache_creation_input_tokens=write,
        cache_read_input_tokens=read,
        output_tokens=out,
    )


def _record(i: int, label: int, imphash: str | None = None) -> DatasetRecord:
    return DatasetRecord(
        sha256=f"{i:064x}",
        family="akira" if label else "benign",
        label=label,
        first_seen=None,
        imphash=imphash,
        tlsh=None,
        features={},
    )


def test_meter_prices_each_token_kind() -> None:
    m = UsageMeter()
    m.add("claude-opus-5-5", _usage(inp=1_000_000, write=1_000_000, read=1_000_000, out=1_000_000))
    t = m.snapshot()
    assert t.calls == 1
    assert t.input_tokens == 3_000_000 and t.output_tokens == 1_000_000
    assert t.cost_usd == pytest.approx(4.00 + 5.00 + 0.20 + 20.00)


def test_sample_is_balanced_and_puts_doubtful_and_distinct_first() -> None:
    akira = [_record(i, 1, imphash="ayni") for i in range(10)]  # birbirinin kopyası
    akira += [_record(100 + i, 1, imphash=f"farkli{i}") for i in range(6)]
    benign = [_record(200 + i, 0) for i in range(20)]
    prob = {r.sha256: 0.99 for r in akira} | {r.sha256: 0.01 for r in benign}
    prob[akira[12].sha256] = 0.55  # modelin kararsız kaldığı zararlı
    prob[benign[3].sha256] = 0.45  # modelin kararsız kaldığı zararsız

    picked = select_sample(akira + benign, lambda r: prob[r.sha256], 8)

    assert sum(r.label for r in picked) == 4 and len(picked) == 8
    assert akira[12] in picked and benign[3] in picked
    # 4 zararlı payının hepsi farklı imphash'li örneklerden gelir; kopyalar sona kalır
    assert len({r.imphash for r in picked if r.label}) == 4
    assert picked == select_sample(akira + benign, lambda r: prob[r.sha256], 8)  # tekrarlanabilir


class _PaidPipeline:
    """Her ajan modunda sabit tutarda API kullanımı yapıyormuş gibi davranır."""

    def with_prediction(self, evidence: Evidence) -> Evidence:
        return evidence

    def decide(self, evidence: Evidence, mode: AnalysisMode) -> AnalysisResult:
        if mode is not AnalysisMode.MODEL_ONLY:
            METER.add("claude-opus-5-5", _usage(out=50_000))  # 1,00 $
        return AnalysisResult(
            evidence=evidence, mode=mode, risk_level=RiskLevel.HIGH_RISK, explanation="x"
        )


def test_experiment_records_cost_and_stops_at_budget(tmp_path: Path) -> None:
    store = EvidenceStore(tmp_path)
    evidence = make_evidence()
    store.put(evidence)
    rec = _record(0, 1).model_copy(update={"sha256": evidence.sample.sha256})
    modes = [AnalysisMode.MODEL_ONLY, AnalysisMode.SINGLE_AGENT, AnalysisMode.DUAL_AGENT]

    rows = run_experiment(
        _PaidPipeline(),  # type: ignore[arg-type]
        [rec] * 5,
        store,
        modes,
        budget_usd=4.5,
    )

    # Örnek başına 2 $; ikinci örnekten sonra üçüncüsü bütçeyi aşacağı için durur.
    assert len(rows) == 2 * len(modes)
    assert {r.cost_usd for r in rows if r.mode is AnalysisMode.MODEL_ONLY} == {0.0}
    assert {r.cost_usd for r in rows if r.mode is AnalysisMode.DUAL_AGENT} == {1.0}
    summary = summarize(rows)
    assert summary["dual"]["total_cost_usd"] == 2.0
    assert summary["model"]["mean_cost_usd"] == 0.0
