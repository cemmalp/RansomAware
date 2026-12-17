"""Veri seti hazırlama (İP1).

* ``labels.csv``: ``sha256,family,label,source,first_seen``
* Örnekler izole ortamda ``<samples_dir>/<sha256>*`` olarak durur (repoya girmez).
* Her örnek için ``Evidence`` JSON'u kanıt deposuna yazılır; böylece deneyler
  canlı örneklere tekrar dokunmadan yeniden çalıştırılabilir.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable, Iterator
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from ransomaware.domain import Evidence, SampleFile
from ransomaware.dynamic import DynamicReportProvider
from ransomaware.features import vectorize
from ransomaware.ingest import sha256_file
from ransomaware.log import get_logger
from ransomaware.static import StaticAnalyzer

log = get_logger(__name__)


class LabelRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    family: str
    label: int = Field(ge=0, le=1)
    source: str = ""
    first_seen: date | None = None


class DatasetRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    sha256: str
    family: str
    label: int
    first_seen: date | None
    imphash: str | None
    tlsh: str | None
    features: dict[str, float]


def read_labels(path: Path) -> list[LabelRow]:
    with path.open(newline="", encoding="utf-8") as fh:
        rows = [
            LabelRow.model_validate(
                {
                    **row,
                    "sha256": row["sha256"].strip().lower(),
                    "family": row["family"].strip().lower(),
                    "first_seen": row.get("first_seen") or None,
                }
            )
            for row in csv.DictReader(fh)
        ]
    seen: set[str] = set()
    unique: list[LabelRow] = []
    for r in rows:
        if r.sha256 in seen:
            log.warning("Mükerrer etiket atlandı: %s", r.sha256)
            continue
        seen.add(r.sha256)
        unique.append(r)
    return unique


LABEL_FIELDS = ("sha256", "family", "label", "source", "first_seen")


def append_labels(path: Path, rows: Iterable[LabelRow]) -> int:
    """Yeni etiketleri ekler; zaten etiketli hash'lere dokunmaz. Eklenen satır sayısını döndürür."""
    existing = {r.sha256 for r in read_labels(path)} if path.is_file() else set()
    new = [r for r in rows if r.sha256 not in existing]
    if not new:
        return 0
    write_header = not path.is_file() or path.stat().st_size == 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=LABEL_FIELDS)
        if write_header:
            writer.writeheader()
        for r in new:
            writer.writerow(r.model_dump(mode="json"))
    return len(new)


def write_labels(path: Path, rows: Iterable[LabelRow]) -> None:
    """labels.csv'yi verilen satırlarla yeniden yazar (geçici dosya + atomik değiştirme)."""
    tmp = path.with_suffix(".csv.tmp")
    with tmp.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=LABEL_FIELDS)
        writer.writeheader()
        for r in rows:
            writer.writerow(r.model_dump(mode="json"))
    tmp.replace(path)


class EvidenceStore:
    def __init__(self, root: Path) -> None:
        self._root = root

    def path(self, sha256: str) -> Path:
        return self._root / f"{sha256}.json"

    def get(self, sha256: str) -> Evidence | None:
        p = self.path(sha256)
        return Evidence.model_validate_json(p.read_text(encoding="utf-8")) if p.is_file() else None

    def put(self, evidence: Evidence) -> None:
        self._root.mkdir(parents=True, exist_ok=True)
        self.path(evidence.sample.sha256).write_text(
            evidence.model_dump_json(indent=2), encoding="utf-8"
        )


def _find_sample(samples_dir: Path, sha256: str) -> Path | None:
    # MalwareBazaar'ın şifreli zip'leri (<sha256>.zip) örnek değildir; açılmış dosya aranır.
    return next(
        (
            p
            for p in sorted(samples_dir.glob(f"{sha256}*"))
            if p.is_file() and p.suffix.lower() not in {".zip", ".part"}
        ),
        None,
    )


def build_dataset(
    labels: Iterable[LabelRow],
    *,
    samples_dir: Path,
    analyzer: StaticAnalyzer,
    reports: DynamicReportProvider,
    evidence_store: EvidenceStore,
) -> Iterator[DatasetRecord]:
    for row in labels:
        evidence = evidence_store.get(row.sha256)
        if evidence is None:
            sample_path = _find_sample(samples_dir, row.sha256)
            if sample_path is None:
                log.warning("Örnek ve kanıt bulunamadı, atlandı: %s", row.sha256)
                continue
            actual = sha256_file(sample_path)
            if actual != row.sha256:
                log.error("Hash uyuşmazlığı, atlandı: %s (gerçek %s)", row.sha256, actual)
                continue
            sample = SampleFile(
                path=sample_path,
                sha256=actual,
                size=sample_path.stat().st_size,
                origin=row.source or "dataset",
                display_name=sample_path.name,
            )
            evidence = Evidence(
                sample=sample,
                static=analyzer.analyze(sample_path, actual),
                dynamic=reports.get(actual),
            )
            evidence_store.put(evidence)
        elif evidence.dynamic is None:
            # Kanıt, rapor indirilmeden önce üretilmiş olabilir (ör. collect-benign). Rapor
            # eksik kalırsa dinamik kapsam sınıfa göre ayrışır ve etiket sızıntısı oluşur.
            dynamic = reports.get(row.sha256)
            if dynamic is not None:
                evidence = evidence.model_copy(update={"dynamic": dynamic})
                evidence_store.put(evidence)

        yield DatasetRecord(
            sha256=row.sha256,
            family=row.family,
            label=row.label,
            first_seen=row.first_seen,
            imphash=evidence.static.imphash,
            tlsh=evidence.static.tlsh,
            features=vectorize(evidence.static, evidence.dynamic),
        )


def save_jsonl(records: Iterable[DatasetRecord], path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(r.model_dump_json() + "\n")
            n += 1
    return n


def load_jsonl(path: Path) -> list[DatasetRecord]:
    with path.open(encoding="utf-8") as fh:
        return [DatasetRecord.model_validate_json(line) for line in fh if line.strip()]
