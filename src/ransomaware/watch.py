"""İndirilenler klasörünü izler; yeni gelen dosyayı açmadan inceler ve riskliyse uyarır.

* Dosya çalıştırılmaz, taşınmaz veya silinmez; yalnızca okunur ve kullanıcı uyarılır.
* İzleme başladığında klasörde zaten olan dosyalar incelenmez.
* İndirmesi süren dosyalar (``.crdownload``, ``.part`` …) beklenir. Dosya ancak boyutu ve
  değişiklik zamanı art arda iki kontrolde aynı kalınca incelenir.
* Klasör belirli aralıklarla taranır. Ek bağımlılık gerektirmez ve her ortamda aynı çalışır.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from ransomaware.domain import AnalysisResult, RiskLevel
from ransomaware.ingest import SourceError
from ransomaware.log import get_logger

log = get_logger(__name__)

# Tarayıcıların indirme sürerken kullandığı geçici uzantılar
PARTIAL_SUFFIXES = frozenset(
    {".crdownload", ".part", ".partial", ".download", ".opdownload", ".tmp"}
)
_IGNORED_NAMES = frozenset({"desktop.ini", "thumbs.db"})
RISKY = frozenset({RiskLevel.SUSPICIOUS, RiskLevel.HIGH_RISK})

Analyze = Callable[[Path], AnalysisResult]
Notify = Callable[[Path, AnalysisResult], None]


@dataclass(frozen=True, slots=True)
class _Stamp:
    size: int
    mtime_ns: int


class DownloadWatcher:
    def __init__(
        self,
        folder: Path,
        analyze: Analyze,
        notify: Notify,
        *,
        notify_levels: Iterable[RiskLevel] = RISKY,
    ) -> None:
        self._folder = folder
        self._analyze = analyze
        self._notify = notify
        self._notify_levels = frozenset(notify_levels)
        self._done: dict[Path, _Stamp] = {}
        self._pending: dict[Path, _Stamp] = {}

    def prime(self) -> int:
        """Klasördeki mevcut dosyaları "görüldü" sayar; sayılarını döndürür."""
        self._done = self._snapshot()
        self._pending.clear()
        return len(self._done)

    def poll(self) -> list[tuple[Path, AnalysisResult]]:
        """Bir kontrol turu. Bu turda incelenen dosyaları ve sonuçlarını döndürür."""
        snapshot = self._snapshot()
        # Silinen dosyaların kaydı tutulmaz; aynı adla yeniden inerse tekrar incelenir.
        self._done = {p: s for p, s in self._done.items() if p in snapshot}
        self._pending = {p: s for p, s in self._pending.items() if p in snapshot}

        results: list[tuple[Path, AnalysisResult]] = []
        for path, stamp in sorted(snapshot.items()):
            if self._done.get(path) == stamp:
                continue
            if self._pending.get(path) != stamp or not self._complete(path, stamp, snapshot):
                self._pending[path] = stamp  # bir sonraki turda hâlâ aynıysa incelenir
                continue
            result = self._inspect(path, stamp)
            if result is not None:
                results.append((path, result))
        return results

    def run(self, interval_s: float, *, stop: Callable[[], bool] = lambda: False) -> None:
        while not stop():
            self.poll()
            time.sleep(interval_s)

    # ------------------------------------------------------------------ yardımcılar

    def _inspect(self, path: Path, stamp: _Stamp) -> AnalysisResult | None:
        try:
            result = self._analyze(path)
        except PermissionError:
            # Tarayıcı veya virüs koruması dosyayı hâlâ tutuyor olabilir; sonraki turda denenir.
            log.info("Dosya şu an okunamıyor, tekrar denenecek: %s", path.name)
            return None
        except (SourceError, OSError) as exc:
            log.warning("İncelenemedi: %s (%s)", path.name, exc)
            self._done[path] = stamp
            self._pending.pop(path, None)
            return None
        self._done[path] = stamp
        self._pending.pop(path, None)
        if result.risk_level in self._notify_levels:
            self._notify(path, result)
        return result

    def _snapshot(self) -> dict[Path, _Stamp]:
        out: dict[Path, _Stamp] = {}
        try:
            entries = list(os.scandir(self._folder))
        except OSError as exc:
            log.warning("Klasör okunamadı: %s", exc)
            return out
        for entry in entries:
            if entry.name.lower() in _IGNORED_NAMES:
                continue
            try:
                if not entry.is_file(follow_symlinks=False):
                    continue
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            out[Path(entry.path)] = _Stamp(st.st_size, st.st_mtime_ns)
        return out

    @staticmethod
    def _complete(path: Path, stamp: _Stamp, snapshot: dict[Path, _Stamp]) -> bool:
        if stamp.size == 0 or path.suffix.lower() in PARTIAL_SUFFIXES:
            return False
        # Firefox önce asıl adla boş dosya, yanında da ``<ad>.part`` oluşturur.
        return not any(path.with_name(path.name + s) in snapshot for s in PARTIAL_SUFFIXES)
