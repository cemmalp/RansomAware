from __future__ import annotations

import random
from datetime import date, timedelta

import pytest

from ransomaware.features import FEATURE_NAMES
from ransomaware.ml import (
    ModelPredictor,
    assign_groups,
    compute_metrics,
    group_split,
    per_family_recall,
    temporal_split,
    train_model,
)
from ransomaware.ml.dataset import DatasetRecord


def test_metrics() -> None:
    m = compute_metrics([1, 1, 0, 0, 1], [1, 0, 0, 1, 1])
    assert (m.tp, m.fn, m.tn, m.fp) == (2, 1, 1, 1)
    assert m.precision == pytest.approx(2 / 3)
    assert m.recall == pytest.approx(2 / 3)
    assert m.fpr == pytest.approx(0.5)


def test_per_family_recall() -> None:
    fams = ["akira", "akira", "lockbit3", "benign"]
    assert per_family_recall(fams, [1, 1, 1, 0], [1, 0, 1, 0]) == {"akira": 0.5, "lockbit3": 1.0}


def test_assign_groups_by_imphash() -> None:
    groups = assign_groups(["h1", "h2", "h1", None], [None] * 4)
    assert groups[0] == groups[2]
    assert len({groups[0], groups[1], groups[3]}) == 3


def _records(n: int = 200, seed: int = 0) -> list[DatasetRecord]:
    rng = random.Random(seed)
    out = []
    for i in range(n):
        label = int(i % 2 == 0)
        feats = {name: rng.random() for name in FEATURE_NAMES}
        # Sentetik ama öğrenilebilir sinyal
        feats["ind_recovery_inhibition"] = float(label * rng.randint(1, 3))
        feats["dyn_files_renamed_log"] = label * 5.0 + rng.random()
        out.append(
            DatasetRecord(
                sha256=f"{i:064x}",
                family="akira" if label else "benign",
                label=label,
                first_seen=date(2024, 1, 1) + timedelta(days=i),
                imphash=f"imp{i // 4}",  # 4'lü varyant grupları
                tlsh=None,
                features=feats,
            )
        )
    return out


def test_group_split_has_no_leakage() -> None:
    recs = _records()
    groups = assign_groups([r.imphash for r in recs], [None] * len(recs))
    sp = group_split([r.label for r in recs], groups, seed=1)
    sp.check_disjoint(groups)
    assert sp.train and sp.val and sp.test
    assert len(sp.train) + len(sp.val) + len(sp.test) == len(recs)


def test_temporal_split_puts_newest_in_test() -> None:
    recs = _records()
    groups = assign_groups([r.imphash for r in recs], [None] * len(recs))
    sp = temporal_split([r.first_seen for r in recs], groups)
    newest_train = max(recs[i].first_seen for i in sp.train)  # type: ignore[type-var]
    oldest_test = min(recs[i].first_seen for i in sp.test)  # type: ignore[type-var]
    assert newest_train < oldest_test


def test_train_and_predict(tmp_path) -> None:  # type: ignore[no-untyped-def]
    recs = _records()
    groups = assign_groups([r.imphash for r in recs], [None] * len(recs))
    sp = group_split([r.label for r in recs], groups, seed=1)
    bundle = train_model(recs, sp, seed=1)
    assert bundle.val_metrics["f1"] >= 0.9
    assert set(bundle.test_sha256) == {recs[i].sha256 for i in sp.test}

    path = tmp_path / "m.joblib"
    bundle.save(path)
    predictor = ModelPredictor.load(path)
    pos = predictor.predict(recs[sp.test[0]].features)
    assert 0.0 <= pos.probability <= 1.0
