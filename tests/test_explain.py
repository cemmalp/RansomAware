"""TreeSHAP açıklamasının doğruluğu ve kullanıcıya gösterimi."""

from __future__ import annotations

import itertools
import math

import numpy as np
import pytest
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.tree import DecisionTreeClassifier

from ransomaware.details import model_reasons
from ransomaware.domain import FeatureContribution, ModelPrediction
from ransomaware.features import FEATURE_NAMES, format_value
from ransomaware.ml.explain import ForestExplainer, TreeArrays, tree_shap
from ransomaware.ml.predictor import ModelPredictor
from ransomaware.ml.training import ModelBundle


def _data(seed: int, n: int = 300, m: int = 5) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    x = rng.normal(size=(n, m))
    y = (x[:, 0] + x[:, 1] * x[:, 2] + rng.normal(size=n) * 0.3 > 0).astype(int)
    return x, y


def _cond_exp(t: TreeArrays, x: np.ndarray, known: set[int], node: int = 0) -> float:
    """Bilinen özellikler x'ten, diğerleri eğitim dağılımından (cover) alınarak beklenen değer."""
    if t.left[node] == -1:
        return float(t.value[node])
    f, left, right = int(t.feature[node]), int(t.left[node]), int(t.right[node])
    if f in known:
        nxt = left if x[f] <= t.threshold[node] else right
        return _cond_exp(t, x, known, nxt)
    return (
        t.cover[left] * _cond_exp(t, x, known, left)
        + t.cover[right] * _cond_exp(t, x, known, right)
    ) / t.cover[node]


def _brute_shapley(t: TreeArrays, x: np.ndarray) -> np.ndarray:
    m = len(x)
    phi = np.zeros(m)
    for i in range(m):
        rest = [j for j in range(m) if j != i]
        for k in range(m):
            for subset in itertools.combinations(rest, k):
                w = math.factorial(k) * math.factorial(m - k - 1) / math.factorial(m)
                s = set(subset)
                phi[i] += w * (_cond_exp(t, x, s | {i}) - _cond_exp(t, x, s))
    return phi


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_tree_shap_matches_brute_force_shapley(seed: int) -> None:
    x, y = _data(seed)
    tree = TreeArrays.from_sklearn(DecisionTreeClassifier(max_depth=6, random_state=seed).fit(x, y))
    for row in x[:4]:
        np.testing.assert_allclose(tree_shap(tree, row), _brute_shapley(tree, row), atol=1e-12)


def test_forest_shap_is_additive() -> None:
    x, y = _data(3)
    rf = RandomForestClassifier(n_estimators=25, min_samples_leaf=2, random_state=0).fit(x, y)
    explainer = ForestExplainer.for_model(rf)
    assert explainer is not None
    for row in x[:10]:
        total = explainer.base_value + explainer.shap_values(row).sum()
        assert total == pytest.approx(rf.predict_proba(row[None, :])[0, 1], abs=1e-9)


def test_unsupported_model_has_no_explainer() -> None:
    x, y = _data(4)
    assert ForestExplainer.for_model(LogisticRegression().fit(x, y)) is None


def _bundle(model: object, names: tuple[str, ...]) -> ModelBundle:
    return ModelBundle(
        model=model,
        model_name="random_forest",
        feature_names=names,
        threshold=0.5,
        val_metrics={},
        test_sha256=[],
        train_size=0,
    )


def test_predictor_attaches_sorted_contributions() -> None:
    names = FEATURE_NAMES[:5]
    x, y = _data(5)
    rf = RandomForestClassifier(n_estimators=20, random_state=0).fit(x, y)
    predictor = ModelPredictor(_bundle(rf, names))
    features = {n: float(v) for n, v in zip(names, x[0], strict=True)}

    p = predictor.predict(features)
    assert predictor.can_explain
    assert p.base_value is not None
    impacts = [abs(c.impact) for c in p.contributions]
    assert impacts == sorted(impacts, reverse=True)
    assert {c.feature for c in p.contributions} <= set(names)

    quick = predictor.predict(features, explain=False)
    assert quick.probability == p.probability
    assert quick.base_value is None
    assert quick.contributions == []


def test_model_reasons_reads_like_a_sentence() -> None:
    p = ModelPrediction(
        probability=0.71,
        threshold=0.5,
        model_name="random_forest",
        base_value=0.5,
        contributions=[
            FeatureContribution(feature="ind_ransom_note", value=4.0, impact=0.138),
            FeatureContribution(feature="entropy", value=6.35, impact=-0.095),
        ],
    )
    rows = model_reasons(p)
    assert rows[0] == ("Modelin gerekçesi", "Ortalama dosya %50, bu dosya %71")
    assert rows[1][1] == "4 işaret → riski 14 puan artırdı"
    assert rows[2][1] == "6.35 / 8 → riski 10 puan azalttı"
    assert model_reasons(p.model_copy(update={"contributions": []})) == []


def test_format_value() -> None:
    assert format_value("has_signature", 1.0) == "Var"
    assert format_value("size_log", math.log1p(2 * 1024 * 1024)) == "2 MB"
    assert format_value("ind_crypto_api", 0.0) == "Bulunmadı"
