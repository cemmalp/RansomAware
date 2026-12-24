"""Tuzak dosyalar. Saldırı, geçici klasörde dosyaları değiştirerek taklit edilir."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from ransomaware.canary import (
    TRAP_NAMES,
    AlertKind,
    CanaryGuard,
    default_folders,
    load_manifest,
    place,
    remove,
)


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def _encrypt_in_place(path: Path) -> None:
    """Fidye yazılımı gibi: dosyayı açar, içeriğini aynı boyutta bozarak üzerine yazar."""
    with path.open("r+b") as fh:
        data = fh.read()
        fh.seek(0)
        fh.write(bytes(b ^ 0x5A for b in data))


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    d = tmp_path / "Belgeler"
    d.mkdir()
    (d / "odev.docx").write_bytes(b"kullanicinin kendi dosyasi")
    return d


def test_place_creates_hidden_unique_traps_and_manifest(folder: Path, tmp_path: Path) -> None:
    manifest = tmp_path / "m.json"
    canaries = place([folder, tmp_path / "yok"], manifest)

    assert sorted(c.path.name for c in canaries) == sorted(TRAP_NAMES)
    assert load_manifest(manifest) == canaries
    for c in canaries:
        data = c.path.read_bytes()
        assert len(data) > 10_000 and hashlib.sha256(data).hexdigest() == c.sha256
    assert len({c.sha256 for c in canaries}) == len(canaries)
    if sys.platform == "win32":
        import ctypes

        attrs = ctypes.windll.kernel32.GetFileAttributesW(str(canaries[0].path))
        assert attrs & 0x2  # gizli


def test_place_never_overwrites_user_file(folder: Path, tmp_path: Path) -> None:
    mine = folder / TRAP_NAMES[0]
    mine.write_bytes(b"benim")
    canaries = place([folder], tmp_path / "m.json")
    assert mine.read_bytes() == b"benim"
    assert mine not in {c.path for c in canaries}


def test_untouched_traps_raise_no_alarm(folder: Path, tmp_path: Path) -> None:
    guard = CanaryGuard(place([folder], tmp_path / "m.json"))
    assert guard.check() == []
    assert guard.check() == []


def test_encrypted_trap_alarms_once(folder: Path, tmp_path: Path) -> None:
    canaries = place([folder], tmp_path / "m.json")
    guard = CanaryGuard(canaries)
    target = canaries[0].path
    _encrypt_in_place(target)

    alerts = guard.check()
    assert [(a.kind, a.path) for a in alerts] == [(AlertKind.CHANGED, target)]
    assert guard.check() == []  # tekrar tekrar uyarmaz


def test_renamed_trap_alarms(folder: Path, tmp_path: Path) -> None:
    canaries = place([folder], tmp_path / "m.json")
    guard = CanaryGuard(canaries)
    c = canaries[1]
    c.path.rename(c.path.with_name(c.path.name + ".akira"))
    assert [a.kind for a in guard.check()] == [AlertKind.MISSING]


def test_mass_change_in_folder_alarms(folder: Path, tmp_path: Path) -> None:
    clock = _Clock()
    guard = CanaryGuard(place([folder], tmp_path / "m.json"), burst_threshold=5, clock=clock)

    for i in range(3):  # normal kullanım: birkaç dosya
        (folder / f"not{i}.txt").write_text("x")
    clock.now = 1
    assert guard.check() == []

    clock.now = 30  # pencere dışına çıkıldı; eski değişiklikler sayılmaz
    assert guard.check() == []
    for i in range(6):
        (folder / f"dosya{i}.txt.locked").write_text("y")
    clock.now = 31
    alerts = guard.check()
    assert [(a.kind, a.path) for a in alerts] == [(AlertKind.BURST, folder)]


def test_remove_deletes_only_traps(folder: Path, tmp_path: Path) -> None:
    manifest = tmp_path / "m.json"
    canaries = place([folder], manifest)
    assert remove(manifest) == len(canaries)
    assert [p.name for p in folder.iterdir()] == ["odev.docx"]
    assert not manifest.exists()
    assert remove(manifest) == 0


def test_cli_place_status_remove(
    folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ransomaware.cli import app
    from ransomaware.config import get_settings

    monkeypatch.setenv("RANSOMAWARE_CANARY_MANIFEST", str(tmp_path / "m.json"))
    get_settings.cache_clear()
    runner = CliRunner()
    try:
        assert runner.invoke(app, ["canary", "place", "--folder", str(folder)]).exit_code == 0
        assert runner.invoke(app, ["canary", "status"]).exit_code == 0
        _encrypt_in_place(folder / TRAP_NAMES[0])
        assert runner.invoke(app, ["canary", "status"]).exit_code == 3
        assert runner.invoke(app, ["canary", "remove"]).exit_code == 0
    finally:
        get_settings.cache_clear()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows bilinen klasörleri")
def test_default_folders_resolve_real_documents() -> None:
    folders = default_folders()
    assert folders and all(f.is_dir() for f in folders)
