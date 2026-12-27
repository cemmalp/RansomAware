"""Deneyler: model / tek ajan / iki ajan yaklaşımlarının karşılaştırılması.

Tüm modlar aynı test örnekleri ve aynı kanıt üzerinde çalıştırılır.

Bağımsız değişken: analiz modu. Bağımlı değişkenler: F1, kesinlik, duyarlılık,
yanlış pozitif/negatif oranları, belirsiz oranı, analiz süresi ve API maliyeti.
Belirsiz sonuçlar ikili ölçütlerde temkinli olarak *pozitif* sayılır ve ayrıca raporlanır.
"""

from __future__ import annotations

import csv
import random
from collections.abc import Callable, Sequence
from pathlib import Path
from statistics import fmean
from typing import Any

from pydantic import BaseModel, ConfigDict

from ransomaware.agents.llm import METER
from ransomaware.domain import AnalysisMode, RiskLevel
from ransomaware.evidence_store import EvidenceStore
from ransomaware.log import get_logger
from ransomaware.ml import compute_metrics, per_family_recall
from ransomaware.ml.dataset import DatasetRecord
from ransomaware.pipeline import AnalysisPipeline

log = get_logger(__name__)


class ExperimentRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    sha256: str
    family: str
    label: int
    mode: AnalysisMode
    risk_level: RiskLevel
    model_probability: float | None
    rounds: int
    duration_s: float
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    notes: str


def run_experiment(
    pipeline: AnalysisPipeline,
    records: Sequence[DatasetRecord],
    evidence_store: EvidenceStore,
    modes: Sequence[AnalysisMode],
    *,
    budget_usd: float | None = None,
) -> list[ExperimentRow]:
    """Her örneği tüm modlarla çalıştırır.

    ``budget_usd`` verilirse, bir sonraki örnek o ana kadarki en pahalı örnek kadar tutsa bile
    bütçe aşılmayacaksa devam edilir; aksi halde deney erken durur.
    """
    rows: list[ExperimentRow] = []
    start_total = METER.snapshot()
    max_sample_cost = 0.0
    for i, rec in enumerate(records, 1):
        spent = (METER.snapshot() - start_total).cost_usd
        if budget_usd is not None and spent + max_sample_cost > budget_usd:
            log.warning(
                "Bütçe sınırı: %.2f $ harcandı, sınır %.2f $. Deney %d/%d örnekte durdu.",
                spent,
                budget_usd,
                i - 1,
                len(records),
            )
            break
        sample_start = METER.snapshot()
        stored = evidence_store.get(rec.sha256)
        if stored is None:
            log.warning("Kanıt bulunamadı, atlandı: %s", rec.sha256)
            continue
        evidence = pipeline.with_prediction(stored)
        for mode in modes:
            before = METER.snapshot()
            result = pipeline.decide(evidence, mode)
            used = METER.snapshot() - before
            rows.append(
                ExperimentRow(
                    sha256=rec.sha256,
                    family=rec.family,
                    label=rec.label,
                    mode=mode,
                    risk_level=result.risk_level,
                    model_probability=evidence.prediction.probability
                    if evidence.prediction
                    else None,
                    rounds=result.rounds,
                    duration_s=result.duration_s,
                    input_tokens=used.input_tokens,
                    output_tokens=used.output_tokens,
                    cost_usd=round(used.cost_usd, 5),
                    notes=" | ".join(result.notes),
                )
            )
        max_sample_cost = max(max_sample_cost, (METER.snapshot() - sample_start).cost_usd)
        log.info(
            "%d/%d örnek tamamlandı (toplam %.2f $)",
            i,
            len(records),
            (METER.snapshot() - start_total).cost_usd,
        )
    return rows


def summarize(rows: Sequence[ExperimentRow]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for mode in dict.fromkeys(r.mode for r in rows):
        sub = [r for r in rows if r.mode == mode]
        y_true = [r.label for r in sub]
        y_pred = [int(r.risk_level.is_positive) for r in sub]
        out[mode.value] = {
            **compute_metrics(y_true, y_pred).summary(),
            "uncertain_rate": round(
                sum(r.risk_level is RiskLevel.UNCERTAIN for r in sub) / len(sub), 4
            ),
            "mean_duration_s": round(fmean(r.duration_s for r in sub), 3),
            "mean_cost_usd": round(fmean(r.cost_usd for r in sub), 4),
            "total_cost_usd": round(sum(r.cost_usd for r in sub), 4),
            "family_recall": per_family_recall([r.family for r in sub], y_true, y_pred),
        }
    return out


def select_sample(
    records: Sequence[DatasetRecord],
    probability: Callable[[DatasetRecord], float | None],
    n: int,
    *,
    seed: int = 42,
) -> list[DatasetRecord]:
    """Ücretli deney için dengeli ve çeşitli bir alt küme seçer.

    * Her sınıftan yarı yarıya örnek alınır.
    * Aynı ``imphash``'e sahip (birbirinin kopyası gibi) örnekler sona bırakılır.
    * Her sınıf payının yarısı, modelin en kararsız kaldığı örneklerden (olasılığı 0,5'e en
      yakın) gelir; ajanların fark yaratabileceği yer burasıdır. Kalanı rastgele seçilir.
    """
    rng = random.Random(seed)  # noqa: S311 - kriptografik değil, örnekleme
    picked: list[DatasetRecord] = []
    for label, quota in ((1, n - n // 2), (0, n // 2)):
        pool = [r for r in records if r.label == label]
        rng.shuffle(pool)
        seen: set[str] = set()
        distinct: list[DatasetRecord] = []
        copies: list[DatasetRecord] = []
        for r in pool:
            key = r.imphash or r.sha256
            (copies if key in seen else distinct).append(r)
            seen.add(key)

        def doubt(r: DatasetRecord) -> float:
            p = probability(r)
            return 1.0 if p is None else abs(p - 0.5)

        hard = sorted(distinct, key=doubt)[: quota // 2]
        hard_ids = {r.sha256 for r in hard}
        rest = [r for r in distinct + copies if r.sha256 not in hard_ids]
        picked += hard + rest[: quota - len(hard)]
    return picked


def write_csv(rows: Sequence[ExperimentRow], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(ExperimentRow.model_fields))
        writer.writeheader()
        for r in rows:
            writer.writerow(r.model_dump(mode="json"))
