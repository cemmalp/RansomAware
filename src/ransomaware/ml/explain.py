"""Model kararının açıklaması: kesin TreeSHAP (Lundberg ve ark., 2018, Algoritma 2).

Her özelliğin, modelin bu dosya için verdiği olasılığı ortalama değerden ne kadar
yukarı ya da aşağı ittiğini hesaplar. Katkıların toplamı ile taban değerin toplamı,
modelin olasılığına tam eşittir (toplanabilirlik). ``shap`` paketi Python 3.14 için
hazır kurulum sunmadığından algoritma burada, yalnızca numpy ile uygulanmıştır;
doğruluğu testlerde kaba kuvvet Shapley hesabıyla karşılaştırılır.

Yalnızca scikit-learn karar ağaçları (ve onların ortalaması olan Random Forest)
desteklenir; başka bir model için ``explain_forest`` ``None`` döner.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

_LEAF = -1


@dataclass(frozen=True, slots=True)
class TreeArrays:
    """Bir karar ağacının TreeSHAP için gereken düz dizileri."""

    left: np.ndarray
    right: np.ndarray
    feature: np.ndarray
    threshold: np.ndarray
    value: np.ndarray  # her düğümde pozitif sınıf olasılığı
    cover: np.ndarray  # her düğüme düşen (ağırlıklı) eğitim örneği

    @classmethod
    def from_sklearn(cls, tree: Any, positive_index: int = 1) -> TreeArrays:
        t = tree.tree_
        counts = t.value[:, 0, :]
        totals = counts.sum(axis=1)
        value = np.divide(
            counts[:, positive_index], totals, out=np.zeros(len(totals)), where=totals > 0
        )
        return cls(
            left=t.children_left,
            right=t.children_right,
            feature=t.feature,
            threshold=t.threshold,
            value=value,
            cover=t.weighted_n_node_samples.astype(np.float64),
        )

    def expected_value(self) -> float:
        leaves = self.left == _LEAF
        return float((self.value[leaves] * self.cover[leaves]).sum() / self.cover[0])


@dataclass(slots=True)
class _Step:
    feature: int
    zero: float  # özellik bilinmezken bu yola düşen örnek oranı
    one: float  # özellik biliniyorken x'in bu yolu izleyip izlemediği (1 ya da 0)
    weight: float


def _extend(path: list[_Step], zero: float, one: float, feature: int) -> list[_Step]:
    n = len(path)
    path = [_Step(s.feature, s.zero, s.one, s.weight) for s in path]
    path.append(_Step(feature, zero, one, 1.0 if n == 0 else 0.0))
    for i in range(n - 1, -1, -1):
        path[i + 1].weight += one * path[i].weight * (i + 1) / (n + 1)
        path[i].weight = zero * path[i].weight * (n - i) / (n + 1)
    return path


def _unwind(path: list[_Step], index: int) -> list[_Step]:
    n = len(path) - 1
    path = [_Step(s.feature, s.zero, s.one, s.weight) for s in path]
    one, zero = path[index].one, path[index].zero
    carry = path[n].weight
    for j in range(n - 1, -1, -1):
        if one != 0:
            tmp = path[j].weight
            path[j].weight = carry * (n + 1) / ((j + 1) * one)
            carry = tmp - path[j].weight * zero * (n - j) / (n + 1)
        else:
            path[j].weight = path[j].weight * (n + 1) / (zero * (n - j))
    for j in range(index, n):
        path[j].feature = path[j + 1].feature
        path[j].zero = path[j + 1].zero
        path[j].one = path[j + 1].one
    return path[:n]


def _unwound_sum(path: list[_Step], index: int) -> float:
    n = len(path) - 1
    one, zero = path[index].one, path[index].zero
    total = 0.0
    if one != 0:
        carry = path[n].weight
        for j in range(n - 1, -1, -1):
            tmp = carry * (n + 1) / ((j + 1) * one)
            total += tmp
            carry = path[j].weight - tmp * zero * (n - j) / (n + 1)
    else:
        for j in range(n - 1, -1, -1):
            total += path[j].weight * (n + 1) / (zero * (n - j))
    return total


def tree_shap(tree: TreeArrays, x: np.ndarray) -> np.ndarray:
    """Tek ağaç için her özelliğin SHAP katkısı (``len(x)`` uzunluğunda)."""
    phi = np.zeros(len(x), dtype=np.float64)

    def recurse(node: int, path: list[_Step], zero: float, one: float, feature: int) -> None:
        path = _extend(path, zero, one, feature)
        if tree.left[node] == _LEAF:
            for i in range(1, len(path)):
                w = _unwound_sum(path, i)
                s = path[i]
                phi[s.feature] += w * (s.one - s.zero) * tree.value[node]
            return
        f = int(tree.feature[node])
        left, right = int(tree.left[node]), int(tree.right[node])
        hot, cold = (left, right) if x[f] <= tree.threshold[node] else (right, left)
        in_zero = in_one = 1.0
        seen = next((k for k in range(1, len(path)) if path[k].feature == f), None)
        if seen is not None:
            in_zero, in_one = path[seen].zero, path[seen].one
            path = _unwind(path, seen)
        c = tree.cover[node]
        recurse(hot, path, in_zero * tree.cover[hot] / c, in_one, f)
        recurse(cold, path, in_zero * tree.cover[cold] / c, 0.0, f)

    recurse(0, [], 1.0, 1.0, -1)
    return phi


@dataclass(frozen=True, slots=True)
class ForestExplainer:
    """Random Forest olasılığının SHAP açıklaması: ağaç katkılarının ortalaması."""

    trees: tuple[TreeArrays, ...]
    base_value: float

    @classmethod
    def for_model(cls, model: Any) -> ForestExplainer | None:
        estimators = getattr(model, "estimators_", None)
        classes = list(getattr(model, "classes_", []))
        if not estimators or 1 not in classes or not all(hasattr(e, "tree_") for e in estimators):
            return None
        pos = classes.index(1)
        trees = tuple(TreeArrays.from_sklearn(e, pos) for e in estimators)
        return cls(trees, float(np.mean([t.expected_value() for t in trees])))

    def shap_values(self, x: np.ndarray) -> np.ndarray:
        total = np.zeros(len(x), dtype=np.float64)
        for t in self.trees:
            total += tree_shap(t, x)
        return total / len(self.trees)
