from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from ransomaware.domain import StaticReport
from ransomaware.evidence_store import EvidenceStore
from ransomaware.ml.benign import collect_benign
from ransomaware.ml.dataset import LabelRow, append_labels, read_labels
from ransomaware.static import StaticAnalyzer
from tests.conftest import SYSTEM_PE

needs_pe = pytest.mark.skipif(not SYSTEM_PE.is_file(), reason="Windows sistem PE dosyası yok")


def _tree(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    (root / "a").mkdir(parents=True)
    (root / "b").mkdir()
    (root / "WinSxS").mkdir()
    shutil.copy(SYSTEM_PE, root / "a" / "one.exe")
    shutil.copy(SYSTEM_PE, root / "b" / "copy.exe")  # aynı içerik → mükerrer
    shutil.copy(SYSTEM_PE, root / "WinSxS" / "skip.exe")
    (root / "a" / "fake.exe").write_bytes(b"not a pe file at all")
    (root / "a" / "readme.txt").write_text("ignored extension")
    return root


@needs_pe
def test_collect_benign_dedup_skip_and_store(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    store = EvidenceStore(tmp_path / "evidence")

    rows, stats = collect_benign([root], analyzer=StaticAnalyzer(), evidence_store=store, limit=100)

    assert len(rows) == 1
    assert stats.duplicates == 1
    assert stats.not_pe == 1
    row = rows[0]
    assert row.label == 0 and row.family == "benign"
    assert row.source == "benign:root"
    assert row.first_seen is not None
    evidence = store.get(row.sha256)
    assert evidence is not None and evidence.static.is_pe


@needs_pe
def test_collect_benign_respects_known_and_limits(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    store = EvidenceStore(tmp_path / "evidence")
    first, _ = collect_benign([root], analyzer=StaticAnalyzer(), evidence_store=store, limit=100)

    again, stats = collect_benign(
        [root],
        analyzer=StaticAnalyzer(),
        evidence_store=store,
        limit=100,
        known_sha256={first[0].sha256},
    )
    assert again == []
    assert stats.duplicates == 2


@pytest.mark.parametrize("signed", [True, False])
def test_unsigned_only_skips_signed_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, signed: bool
) -> None:
    (tmp_path / "root").mkdir()
    (tmp_path / "root" / "a.exe").write_bytes(b"MZ")

    def fake(_self: StaticAnalyzer, _path: Path, sha256: str) -> StaticReport:
        return StaticReport(sha256=sha256, size=2, entropy=1.0, is_pe=True, has_signature=signed)

    monkeypatch.setattr(StaticAnalyzer, "analyze", fake)
    rows, stats = collect_benign(
        [tmp_path / "root"],
        analyzer=StaticAnalyzer(),
        evidence_store=EvidenceStore(tmp_path / "evidence"),
        limit=10,
        unsigned_only=True,
    )
    assert (len(rows), stats.signed_skipped) == ((0, 1) if signed else (1, 0))


def test_append_labels_does_not_override(tmp_path: Path) -> None:
    labels = tmp_path / "labels.csv"
    akira = LabelRow(sha256="a" * 64, family="akira", label=1, source="mb")
    assert append_labels(labels, [akira]) == 1

    clash = LabelRow(sha256="a" * 64, family="benign", label=0, source="benign:x")
    other = LabelRow(sha256="b" * 64, family="benign", label=0, source="benign:x")
    assert append_labels(labels, [clash, other]) == 1

    rows = {r.sha256: r for r in read_labels(labels)}
    assert rows["a" * 64].family == "akira"
    assert rows["b" * 64].label == 0
