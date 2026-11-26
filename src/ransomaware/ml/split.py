"""Veri sızıntısını önleyen eğitim/doğrulama/test bölmeleri.

Aynı dosyanın veya çok benzer varyantların hem eğitimde hem testte bulunmaması için
örnekler önce *benzerlik gruplarına* ayrılır (aynı imphash veya TLSH mesafesi eşik
altında), bölme grup düzeyinde yapılır. Alternatif olarak tarih bazlı bölme,
"daha önce görülmemiş" örneklerde başarıyı ölçer.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np
from sklearn.model_selection import StratifiedGroupKFold

from ransomaware.log import get_logger

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Split:
    train: list[int]
    val: list[int]
    test: list[int]

    def check_disjoint(self, groups: Sequence[str]) -> None:
        sets = [{groups[i] for i in idx} for idx in (self.train, self.val, self.test)]
        if sets[0] & sets[1] or sets[0] & sets[2] or sets[1] & sets[2]:
            raise AssertionError("Benzerlik grupları bölmeler arasında sızıyor.")


class _UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def assign_groups(
    imphashes: Sequence[str | None],
    tlsh_hashes: Sequence[str | None],
    *,
    tlsh_threshold: int = 40,
) -> list[str]:
    """Benzer örnekleri aynı gruba toplar ve her örnek için grup kimliği döndürür."""
    n = len(imphashes)
    uf = _UnionFind(n)

    by_imphash: dict[str, int] = {}
    for i, h in enumerate(imphashes):
        if h:
            if h in by_imphash:
                uf.union(by_imphash[h], i)
            else:
                by_imphash[h] = i

    indexed = [(i, h) for i, h in enumerate(tlsh_hashes) if h]
    if indexed:
        try:
            import tlsh
        except ImportError:
            log.warning("py-tlsh kurulu değil; yalnızca imphash ile gruplanıyor.")
        else:
            for a in range(len(indexed)):
                ia, ha = indexed[a]
                for b in range(a + 1, len(indexed)):
                    ib, hb = indexed[b]
                    if tlsh.diff(ha, hb) <= tlsh_threshold:
                        uf.union(ia, ib)

    return [f"g{uf.find(i)}" for i in range(n)]


def group_split(
    labels: Sequence[int],
    groups: Sequence[str],
    *,
    test_size: float = 0.2,
    val_size: float = 0.1,
    seed: int = 42,
) -> Split:
    """Sınıf oranını koruyarak grup düzeyinde bölme."""
    idx = np.arange(len(labels))
    y = np.asarray(labels)
    g = np.asarray(groups)

    n_test = max(2, round(1 / test_size))
    train_val, test = next(
        StratifiedGroupKFold(n_splits=n_test, shuffle=True, random_state=seed).split(idx, y, g)
    )
    inner_ratio = val_size / (1 - test_size)
    n_val = max(2, round(1 / inner_ratio))
    tr, va = next(
        StratifiedGroupKFold(n_splits=n_val, shuffle=True, random_state=seed).split(
            train_val, y[train_val], g[train_val]
        )
    )
    split = Split(
        train=sorted(train_val[tr].tolist()),
        val=sorted(train_val[va].tolist()),
        test=sorted(test.tolist()),
    )
    split.check_disjoint(groups)
    return split


def temporal_split(
    dates: Sequence[date | None],
    groups: Sequence[str],
    *,
    test_size: float = 0.2,
    val_size: float = 0.1,
) -> Split:
    """En yeni grupları teste ayırır. Tarihi olmayan örnekler eğitimde kalır."""
    first: dict[str, date] = {}
    members: dict[str, list[int]] = defaultdict(list)
    for i, (d, grp) in enumerate(zip(dates, groups, strict=True)):
        members[grp].append(i)
        if d is not None and (grp not in first or d < first[grp]):
            first[grp] = d

    undated = [i for grp, m in members.items() if grp not in first for i in m]
    ordered = sorted(first, key=lambda grp: first[grp])
    total = sum(len(members[grp]) for grp in ordered)

    test: list[int] = []
    val: list[int] = []
    for grp in reversed(ordered):
        if len(test) < test_size * total:
            test += members[grp]
        elif len(val) < val_size * total:
            val += members[grp]
        else:
            break
    taken = set(test) | set(val)
    train = [i for grp in ordered for i in members[grp] if i not in taken] + undated
    split = Split(train=sorted(train), val=sorted(val), test=sorted(test))
    split.check_disjoint(groups)
    return split
