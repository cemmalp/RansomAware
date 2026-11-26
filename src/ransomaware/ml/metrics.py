"""Başarı ölçütleri: kesinlik, duyarlılık, F1, yanlış pozitif / negatif oranları."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict


class Metrics(BaseModel):
    model_config = ConfigDict(frozen=True)

    tp: int
    fp: int
    tn: int
    fn: int

    @property
    def support(self) -> int:
        return self.tp + self.fp + self.tn + self.fn

    @property
    def precision(self) -> float:
        return _div(self.tp, self.tp + self.fp)

    @property
    def recall(self) -> float:
        return _div(self.tp, self.tp + self.fn)

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return _div(2 * p * r, p + r)

    @property
    def accuracy(self) -> float:
        return _div(self.tp + self.tn, self.support)

    @property
    def fpr(self) -> float:
        return _div(self.fp, self.fp + self.tn)

    @property
    def fnr(self) -> float:
        return _div(self.fn, self.fn + self.tp)

    def summary(self) -> dict[str, float | int]:
        return {
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
            "accuracy": round(self.accuracy, 4),
            "fpr": round(self.fpr, 4),
            "fnr": round(self.fnr, 4),
            "tp": self.tp,
            "fp": self.fp,
            "tn": self.tn,
            "fn": self.fn,
            "support": self.support,
        }


def _div(a: float, b: float) -> float:
    return a / b if b else 0.0


def compute_metrics(y_true: Sequence[int], y_pred: Sequence[int]) -> Metrics:
    tp = fp = tn = fn = 0
    for t, p in zip(y_true, y_pred, strict=True):
        if t and p:
            tp += 1
        elif t:
            fn += 1
        elif p:
            fp += 1
        else:
            tn += 1
    return Metrics(tp=tp, fp=fp, tn=tn, fn=fn)


def per_family_recall(
    families: Sequence[str], y_true: Sequence[int], y_pred: Sequence[int]
) -> dict[str, float]:
    """Her zararlı aile için tespit oranı (ör. akira, lockbit3)."""
    hit: dict[str, int] = defaultdict(int)
    tot: dict[str, int] = defaultdict(int)
    for fam, t, p in zip(families, y_true, y_pred, strict=True):
        if t:
            tot[fam] += 1
            hit[fam] += int(bool(p))
    return {fam: round(hit[fam] / tot[fam], 4) for fam in sorted(tot)}
