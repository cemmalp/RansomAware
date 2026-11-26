"""Statik ve dinamik bulguları sabit sıralı sayısal özellik vektörüne dönüştürür.

Özellik adları ve sırası modelle birlikte kaydedilir; çıkarım sırasında aynı sıra
zorunlu tutulur. Yeni özellik eklemek modeli yeniden eğitmeyi gerektirir.
"""

from __future__ import annotations

import math
from statistics import fmean

from ransomaware.domain import DynamicReport, StaticReport
from ransomaware.static.indicators import CATEGORY_KEYS

STATIC_FEATURES: tuple[str, ...] = (
    "size_log",
    "entropy",
    "is_pe",
    "is_dll",
    "is_64bit",
    "num_sections",
    "max_section_entropy",
    "mean_section_entropy",
    "num_exec_sections",
    "num_wx_sections",
    "num_imports",
    "num_import_dlls",
    "has_signature",
    "has_overlay",
    *(f"ind_{k}" for k in CATEGORY_KEYS),
)

DYNAMIC_FEATURES: tuple[str, ...] = (
    "has_dynamic",
    "dyn_files_written_log",
    "dyn_files_renamed_log",
    "dyn_files_deleted_log",
    "dyn_distinct_extensions",
    "dyn_ransom_note_drops",
    "dyn_recovery_inhibition",
    "dyn_num_processes",
    "dyn_num_network_hosts",
    "dyn_num_signatures",
)

FEATURE_NAMES: tuple[str, ...] = STATIC_FEATURES + DYNAMIC_FEATURES


def _log1p(x: int | float) -> float:
    return math.log1p(max(0.0, float(x)))


def vectorize(static: StaticReport, dynamic: DynamicReport | None) -> dict[str, float]:
    sec_entropies = [s.entropy for s in static.sections] or [0.0]
    feats: dict[str, float] = {
        "size_log": _log1p(static.size),
        "entropy": static.entropy,
        "is_pe": float(static.is_pe),
        "is_dll": float(static.is_dll),
        "is_64bit": float(static.is_64bit),
        "num_sections": float(len(static.sections)),
        "max_section_entropy": max(sec_entropies),
        "mean_section_entropy": fmean(sec_entropies),
        "num_exec_sections": float(sum(s.executable for s in static.sections)),
        "num_wx_sections": float(sum(s.executable and s.writable for s in static.sections)),
        "num_imports": float(len(static.imports)),
        "num_import_dlls": float(len({i.split("!", 1)[0] for i in static.imports})),
        "has_signature": float(static.has_signature),
        "has_overlay": float(static.has_overlay),
    }
    for key in CATEGORY_KEYS:
        feats[f"ind_{key}"] = float(static.indicator_counts.get(key, 0))

    d = dynamic
    feats.update(
        {
            "has_dynamic": float(d is not None),
            "dyn_files_written_log": _log1p(d.files_written) if d else 0.0,
            "dyn_files_renamed_log": _log1p(d.files_renamed) if d else 0.0,
            "dyn_files_deleted_log": _log1p(d.files_deleted) if d else 0.0,
            "dyn_distinct_extensions": float(d.distinct_extensions_written) if d else 0.0,
            "dyn_ransom_note_drops": float(d.ransom_note_drops) if d else 0.0,
            "dyn_recovery_inhibition": float(d.recovery_inhibition_commands) if d else 0.0,
            "dyn_num_processes": float(len(d.processes)) if d else 0.0,
            "dyn_num_network_hosts": float(len(d.network_hosts)) if d else 0.0,
            "dyn_num_signatures": float(len(d.signatures)) if d else 0.0,
        }
    )
    assert tuple(feats) == FEATURE_NAMES, "özellik sırası FEATURE_NAMES ile uyuşmuyor"  # noqa: S101
    return feats


def to_row(features: dict[str, float], names: tuple[str, ...] = FEATURE_NAMES) -> list[float]:
    missing = [n for n in names if n not in features]
    if missing:
        raise KeyError(f"Eksik özellikler: {missing}")
    return [features[n] for n in names]
