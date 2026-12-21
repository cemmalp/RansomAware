"""ZIP arşivlerinin içindeki dosyaları tek tek inceler.

Dosyalar diske çıkarılmaz; bellekte okunur ve hiçbir zaman çalıştırılmaz. Boyut, dosya sayısı ve iç
içe arşiv derinliği sınırlıdır. Sınır aşılırsa veya şifreli dosya varsa rapor "eksik" sayılır ve
arşive "güvenli" denmez.
"""

from __future__ import annotations

import io
import unicodedata
import zipfile
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import PureWindowsPath

from ransomaware.domain import ArchiveReport, Evidence, RiskLevel
from ransomaware.static.formats import is_active_name, is_zip_archive

Judge = Callable[[bytes, str], Evidence]
Verdict = Callable[[Evidence], RiskLevel]

_ORDER = (RiskLevel.SAFE, RiskLevel.UNCERTAIN, RiskLevel.SUSPICIOUS, RiskLevel.HIGH_RISK)
_MAX_NAMES = 5
_MAX_NAME_CHARS = 60


@dataclass
class _Budget:
    files: int = 300
    inflated: int = 64 * 1024 * 1024


class ArchiveInspector:
    def __init__(self, judge: Judge, verdict: Verdict, *, max_depth: int = 2) -> None:
        self._judge = judge
        self._verdict = verdict
        self._max_depth = max_depth

    def inspect(self, data: bytes) -> ArchiveReport:
        return self._inspect(data, _Budget(), depth=1)

    def _inspect(self, data: bytes, budget: _Budget, *, depth: int) -> ArchiveReport:
        total = inspected = 0
        encrypted = False
        complete = True
        worst = RiskLevel.SAFE
        risky: list[str] = []
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                infos = [i for i in zf.infolist() if not i.is_dir()]
                total = len(infos)
                # Dizinde görünmeyen baştaki veri, başka bir programda farklı açılabilir.
                complete = min((i.header_offset for i in zf.infolist()), default=0) == 0
                # Sınır dolarsa önce çalıştırılabilir dosyalar incelenmiş olsun.
                for info in sorted(infos, key=lambda i: not is_active_name(i.filename)):
                    if info.flag_bits & 0x1:
                        encrypted, complete = True, False
                        continue
                    if budget.files <= 0:
                        complete = False
                        break
                    budget.files -= 1
                    content = _read(zf, info, budget)
                    if content is None:
                        complete = False
                        continue
                    level = self._member_level(content, _base_name(info.filename), budget, depth)
                    inspected += 1
                    worst = max(worst, level, key=_ORDER.index)
                    if level in {RiskLevel.SUSPICIOUS, RiskLevel.HIGH_RISK}:
                        risky.append(_display_name(info.filename))
        except (zipfile.BadZipFile, NotImplementedError, OSError, ValueError):
            complete = False
        return ArchiveReport(
            file_count=total,
            inspected_count=inspected,
            encrypted=encrypted,
            complete=complete,
            worst=worst,
            risky_count=len(risky),
            risky_names=risky[:_MAX_NAMES],
        )

    def _member_level(self, data: bytes, name: str, budget: _Budget, depth: int) -> RiskLevel:
        evidence = self._judge(data, name)
        if is_zip_archive(evidence.static.file_format) and depth < self._max_depth:
            nested = self._inspect(data, budget, depth=depth + 1)
            evidence = evidence.model_copy(update={"archive": nested})
        return self._verdict(evidence)


def _read(zf: zipfile.ZipFile, info: zipfile.ZipInfo, budget: _Budget) -> bytes | None:
    """Üyeyi sınır içinde okur. Başlıktaki boyuta güvenilmez."""
    try:
        with zf.open(info) as fh:
            content = fh.read(budget.inflated + 1)
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError, OSError):
        return None
    if len(content) > budget.inflated:
        return None
    budget.inflated -= len(content)
    return content


def _base_name(name: str) -> str:
    return PureWindowsPath(name).name or "adsiz"


def _display_name(name: str) -> str:
    """Arşivdeki ad saldırgan kontrolündedir; yönü değiştiren ve görünmeyen karakterler atılır."""
    clean = "".join(c for c in _base_name(name) if unicodedata.category(c)[0] != "C")
    return clean if len(clean) <= _MAX_NAME_CHARS else clean[: _MAX_NAME_CHARS - 1] + "…"
