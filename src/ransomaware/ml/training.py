"""Model eğitimi.

Aday modeller (Random Forest, kuruluysa XGBoost) doğrulama kümesinde F1 ile
karşılaştırılır; karar eşiği yine doğrulama kümesinde ayarlanır. Test kümesi
yalnızca nihai raporlama için kullanılır ve hash listesi modelle birlikte saklanır.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier

from ransomaware.features import FEATURE_NAMES, STATIC_FEATURES, to_row
from ransomaware.log import get_logger
from ransomaware.ml.dataset import DatasetRecord
from ransomaware.ml.metrics import Metrics, compute_metrics
from ransomaware.ml.split import Split

log = get_logger(__name__)

BUNDLE_VERSION = 1


@dataclass
class ModelBundle:
    model: Any
    model_name: str
    feature_names: tuple[str, ...]
    threshold: float
    val_metrics: dict[str, float | int]
    test_sha256: list[str]
    train_size: int
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    version: int = BUNDLE_VERSION

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, path)

    @staticmethod
    def load(path: Path) -> ModelBundle:
        # joblib/pickle yalnızca güvenilir (kendi ürettiğimiz) model dosyalarıyla kullanılmalıdır.
        bundle = joblib.load(path)
        if not isinstance(bundle, ModelBundle) or bundle.version != BUNDLE_VERSION:
            raise ValueError(f"Uyumsuz model dosyası: {path}")
        return bundle

    def predict_proba(self, rows: np.ndarray) -> np.ndarray:
        proba: np.ndarray = self.model.predict_proba(rows)[:, 1]
        return proba


def to_matrix(
    records: Sequence[DatasetRecord], names: tuple[str, ...] = FEATURE_NAMES
) -> tuple[np.ndarray, np.ndarray]:
    x = np.asarray([to_row(r.features, names) for r in records], dtype=np.float64)
    y = np.asarray([r.label for r in records], dtype=np.int64)
    return x, y


def _random_forest(seed: int, _y: np.ndarray) -> Any:
    return RandomForestClassifier(
        n_estimators=500,
        class_weight="balanced_subsample",
        min_samples_leaf=2,
        n_jobs=-1,
        random_state=seed,
    )


def _xgboost(seed: int, y: np.ndarray) -> Any:
    from xgboost.sklearn import XGBClassifier

    pos = max(1, int(y.sum()))
    neg = max(1, int(len(y) - y.sum()))
    return XGBClassifier(
        n_estimators=400,
        max_depth=6,
        learning_rate=0.05,
        subsample=0.9,
        colsample_bytree=0.9,
        scale_pos_weight=neg / pos,
        eval_metric="logloss",
        random_state=seed,
        n_jobs=-1,
    )


def candidate_factories() -> dict[str, Callable[[int, np.ndarray], Any]]:
    factories: dict[str, Callable[[int, np.ndarray], Any]] = {"random_forest": _random_forest}
    try:
        import xgboost  # noqa: F401
    except ImportError:
        log.info("xgboost kurulu değil; yalnızca Random Forest denenecek.")
    else:
        factories["xgboost"] = _xgboost
    return factories


def tune_threshold(y_true: np.ndarray, proba: np.ndarray) -> tuple[float, Metrics]:
    """F1'i en yükselten eşiği seçer; eşitlikte yanlış pozitif oranı düşük olan tercih edilir."""
    best_t, best_m = 0.5, compute_metrics(y_true.tolist(), (proba >= 0.5).astype(int).tolist())
    if len(set(y_true.tolist())) < 2:
        return best_t, best_m
    for t in np.round(np.arange(0.05, 0.96, 0.01), 2):
        m = compute_metrics(y_true.tolist(), (proba >= t).astype(int).tolist())
        if (m.f1, -m.fpr) > (best_m.f1, -best_m.fpr):
            best_t, best_m = float(t), m
    return best_t, best_m


def train_model(
    records: Sequence[DatasetRecord],
    split: Split,
    *,
    seed: int = 42,
    feature_names: tuple[str, ...] = FEATURE_NAMES,
) -> ModelBundle:
    x, y = to_matrix(records, feature_names)
    x_tr, y_tr = x[split.train], y[split.train]
    x_va, y_va = x[split.val], y[split.val]
    if len(set(y_tr.tolist())) < 2:
        raise ValueError("Eğitim kümesinde iki sınıf da bulunmalıdır (zararlı ve zararsız).")

    best: ModelBundle | None = None
    for name, factory in candidate_factories().items():
        model = factory(seed, y_tr)
        model.fit(x_tr, y_tr)
        proba = model.predict_proba(x_va)[:, 1] if len(x_va) else np.empty(0)
        threshold, m = (
            tune_threshold(y_va, proba) if len(x_va) else (0.5, Metrics(tp=0, fp=0, tn=0, fn=0))
        )
        log.info("%s doğrulama: %s (eşik %.2f)", name, m.summary(), threshold)
        candidate = ModelBundle(
            model=model,
            model_name=name,
            feature_names=feature_names,
            threshold=threshold,
            val_metrics=m.summary(),
            test_sha256=[records[i].sha256 for i in split.test],
            train_size=len(split.train),
        )
        if best is None or _key(candidate) > _key(best):
            best = candidate

    assert best is not None  # noqa: S101 - en az bir aday her zaman vardır
    return best


def dynamic_coverage(records: Sequence[DatasetRecord]) -> dict[int, float]:
    """Her sınıf için sandbox raporu bulunan örnek oranı."""
    out: dict[int, float] = {}
    for label in (0, 1):
        sub = [r for r in records if r.label == label]
        out[label] = sum(r.features["has_dynamic"] > 0 for r in sub) / len(sub) if sub else 0.0
    return out


def choose_feature_names(
    records: Sequence[DatasetRecord], *, max_coverage_gap: float = 0.2
) -> tuple[tuple[str, ...], str]:
    """Dinamik rapor kapsamı sınıflar arasında dengesizse yalnızca statik özellikleri seçer.

    Ör. raporların neredeyse hepsi zararlı örneklere aitse model "raporu var = zararlı"
    kısayolunu öğrenir (etiket sızıntısı). Bu durumda dinamik bulgular modele değil
    yalnızca ajanların kanıtına girer.
    """
    cov = dynamic_coverage(records)
    gap = abs(cov[1] - cov[0])
    if gap > max_coverage_gap:
        return STATIC_FEATURES, (
            f"Dinamik rapor kapsamı dengesiz (zararlı %{cov[1] * 100:.0f}, zararsız "
            f"%{cov[0] * 100:.0f}); sızıntıyı önlemek için yalnızca statik özellikler kullanıldı."
        )
    return FEATURE_NAMES, (
        f"Dinamik rapor kapsamı dengeli (zararlı %{cov[1] * 100:.0f}, zararsız "
        f"%{cov[0] * 100:.0f}); tüm özellikler kullanıldı."
    )


def _key(b: ModelBundle) -> tuple[float, float]:
    return float(b.val_metrics["f1"]), -float(b.val_metrics["fpr"])
