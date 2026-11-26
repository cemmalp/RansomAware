"""Deneyler (İP6): model / tek ajan / iki ajan yaklaşımlarının karşılaştırılması.

Tüm modlar aynı test örnekleri ve aynı kanıt üzerinde çalıştırılır.

Bağımsız değişken: analiz modu. Bağımlı değişkenler: F1, kesinlik, duyarlılık,
yanlış pozitif/negatif oranları, belirsiz oranı ve analiz süresi.
Belirsiz sonuçlar ikili ölçütlerde temkinli olarak *pozitif* sayılır ve ayrıca raporlanır.
"""

from __future__ import annotations

import csv
from collections.abc import Sequence
from pathlib import Path
from statistics import fmean
from typing import Any

from pydantic import BaseModel, ConfigDict

from ransomaware.domain import AnalysisMode, RiskLevel
from ransomaware.log import get_logger
from ransomaware.ml import compute_metrics, per_family_recall
from ransomaware.ml.dataset import DatasetRecord, EvidenceStore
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
    notes: str


def run_experiment(
    pipeline: AnalysisPipeline,
    records: Sequence[DatasetRecord],
    evidence_store: EvidenceStore,
    modes: Sequence[AnalysisMode],
) -> list[ExperimentRow]:
    rows: list[ExperimentRow] = []
    for i, rec in enumerate(records, 1):
        stored = evidence_store.get(rec.sha256)
        if stored is None:
            log.warning("Kanıt bulunamadı, atlandı: %s", rec.sha256)
            continue
        evidence = pipeline.with_prediction(stored)
        for mode in modes:
            result = pipeline.decide(evidence, mode)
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
                    notes=" | ".join(result.notes),
                )
            )
        log.info("%d/%d örnek tamamlandı", i, len(records))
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
            "family_recall": per_family_recall([r.family for r in sub], y_true, y_pred),
        }
    return out


def write_csv(rows: Sequence[ExperimentRow], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(ExperimentRow.model_fields))
        writer.writeheader()
        for r in rows:
            writer.writerow(r.model_dump(mode="json"))
