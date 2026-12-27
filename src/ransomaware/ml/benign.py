"""Zararsız (benign) örnek toplama.

Yerel diskteki meşru PE dosyalarını tarar, statik analiz kanıtını kanıt deposuna yazar
ve ``labels.csv`` için ``benign`` etiketli satırlar üretir. Dosyaların kendisi
kopyalanmaz ve repoya girmez.

Çeşitlilik için:
* Her dizinden en fazla ``max_per_dir`` dosya, tohum (seed) ile tekrarlanabilir
  rastgele seçilir; böylece tek bir dizin (ör. System32) veri setine hâkim olmaz.
* WinSxS gibi aynı dosyanın sürümlerini barındıran dizinler varsayılan olarak atlanır.
* Aynı içerik (aynı SHA-256) yalnızca bir kez alınır.
* ``unsigned_only`` gömülü imzası olmayan dosyaları seçer. Zararsız sınıfın neredeyse tamamı
  imzalı olursa model "imzasız = zararlı" kısayolunu öğrenir.

Not: Bir dosyanın sistem dizininde bulunması zararsız olduğunu garanti etmez.
Toplama yalnızca güvenilir, temiz kurulumlu bir makinede yapılmalıdır.
"""

from __future__ import annotations

import os
import random
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from ransomaware.domain import Evidence, SampleFile
from ransomaware.evidence_store import EvidenceStore
from ransomaware.ingest import sha256_file
from ransomaware.log import get_logger
from ransomaware.ml.dataset import LabelRow
from ransomaware.static import StaticAnalyzer

log = get_logger(__name__)

DEFAULT_EXTENSIONS: tuple[str, ...] = (".exe", ".dll")
DEFAULT_SKIP_DIRS: frozenset[str] = frozenset(
    {"winsxs", "installer", "$recycle.bin", "servicing", "softwaredistribution", "temp"}
)


@dataclass(frozen=True, slots=True)
class CollectStats:
    scanned: int = 0
    collected: int = 0
    duplicates: int = 0
    not_pe: int = 0
    signed_skipped: int = 0
    errors: int = 0


def _iter_candidates(
    roots: Sequence[Path],
    *,
    extensions: frozenset[str],
    skip_dirs: frozenset[str],
    max_per_dir: int,
    max_bytes: int,
    rng: random.Random,
) -> Iterator[Path]:
    """Kökler arasında sırayla (round-robin) dolaşır; limit tek bir köke harcanmaz."""
    walkers = [
        _iter_root(
            root,
            extensions=extensions,
            skip_dirs=skip_dirs,
            max_per_dir=max_per_dir,
            max_bytes=max_bytes,
            rng=rng,
        )
        for root in roots
    ]
    while walkers:
        for walker in list(walkers):
            path = next(walker, None)
            if path is None:
                walkers.remove(walker)
            else:
                yield path


def _iter_root(
    root: Path,
    *,
    extensions: frozenset[str],
    skip_dirs: frozenset[str],
    max_per_dir: int,
    max_bytes: int,
    rng: random.Random,
) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root, onerror=lambda e: None):
        dirnames[:] = sorted(d for d in dirnames if d.lower() not in skip_dirs)
        files = sorted(f for f in filenames if Path(f).suffix.lower() in extensions)
        rng.shuffle(files)
        taken = 0
        for name in files:
            if taken >= max_per_dir:
                break
            path = Path(dirpath) / name
            try:
                if not path.is_file() or path.is_symlink():
                    continue
                if path.stat().st_size > max_bytes:
                    continue
            except OSError:
                continue
            taken += 1
            yield path


def collect_benign(
    roots: Sequence[Path],
    *,
    analyzer: StaticAnalyzer,
    evidence_store: EvidenceStore,
    limit: int,
    max_per_dir: int = 25,
    max_bytes: int = 64 * 1024 * 1024,
    extensions: Iterable[str] = DEFAULT_EXTENSIONS,
    skip_dirs: Iterable[str] = DEFAULT_SKIP_DIRS,
    known_sha256: Iterable[str] = (),
    unsigned_only: bool = False,
    seed: int = 42,
) -> tuple[list[LabelRow], CollectStats]:
    seen = set(known_sha256)
    rows: list[LabelRow] = []
    scanned = duplicates = not_pe = signed_skipped = errors = 0

    candidates = _iter_candidates(
        roots,
        extensions=frozenset(e.lower() for e in extensions),
        skip_dirs=frozenset(d.lower() for d in skip_dirs),
        max_per_dir=max_per_dir,
        max_bytes=max_bytes,
        rng=random.Random(seed),  # noqa: S311 - kriptografik değil, örnekleme
    )
    for path in candidates:
        if len(rows) >= limit:
            break
        scanned += 1
        try:
            sha = sha256_file(path)
            if sha in seen:
                duplicates += 1
                continue
            static = analyzer.analyze(path, sha)
            stat = path.stat()
        except (OSError, ValueError) as exc:
            errors += 1
            log.debug("Atlandı (%s): %s", exc, path)
            continue
        seen.add(sha)
        if not static.is_pe:
            not_pe += 1
            continue
        if unsigned_only and static.has_signature:
            signed_skipped += 1
            continue

        evidence_store.put(
            Evidence(
                sample=SampleFile(
                    path=path,
                    sha256=sha,
                    size=stat.st_size,
                    origin=str(path),
                    display_name=path.name,
                ),
                static=static,
            )
        )
        rows.append(
            LabelRow(
                sha256=sha,
                family="benign",
                label=0,
                source=f"benign:{_root_label(path, roots)}",
                first_seen=_file_date(stat.st_mtime),
            )
        )
        if len(rows) % 100 == 0:
            log.info("%d zararsız örnek toplandı", len(rows))

    stats = CollectStats(
        scanned=scanned,
        collected=len(rows),
        duplicates=duplicates,
        not_pe=not_pe,
        signed_skipped=signed_skipped,
        errors=errors,
    )
    return rows, stats


def _root_label(path: Path, roots: Sequence[Path]) -> str:
    for root in roots:
        if path.is_relative_to(root):
            return root.name or str(root)
    return "unknown"


def _file_date(mtime: float) -> date:
    # Dosya değişiklik tarihi, tarih bazlı bölme için "ilk görülme" yaklaşığıdır.
    return datetime.fromtimestamp(mtime, tz=UTC).date()
