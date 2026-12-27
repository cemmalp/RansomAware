"""Tuzak (canary) dosyalar: fidye yazılımını dosyaları şifrelerken yakalamak için.

Statik analiz bir zararlıyı kaçırırsa son savunma hattı budur. Kullanıcının klasörlerine,
gerçek belge gibi görünen gizli dosyalar konur ve özetleri kaydedilir. Bir dosya değişirse,
silinirse veya adı değişirse fidye yazılımı çalışıyor olabilir ve hemen alarm verilir.

Ayrıca tuzakların bulunduğu klasörlerde kısa sürede çok sayıda dosya değişirse (toplu
şifreleme veya toplu yeniden adlandırma) da alarm verilir. Bu denetim yalnızca klasörün ilk
düzeyine bakar; alt klasörleri dolaşmadığı için bilgisayarı yormaz.

* Tuzaklar dosya adlarına göre alfabetik dolaşan zararlıların ilk ve son uğrayacağı adları
  taşır (``!…``, ``zz…``). Dosyalar gizlidir; kullanıcı Gezgin'de görmez.
* Kaldırırken yalnızca kayıtta olan ve adı tuzak adlarından biri olan dosyalar silinir;
  kullanıcının kendi dosyalarına dokunulmaz.
* Bu modül hiçbir süreci durdurmaz veya dosya taşımaz; yalnızca uyarır.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sys
import time
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path

from ransomaware.log import get_logger

log = get_logger(__name__)

# Gerçek belge adlarına benzer; alfabetik sıralamada başta ve sonda yer alır.
TRAP_NAMES = ("!Hesap_Ozeti_2026.docx", "~Sozlesme_Taslak.xlsx", "zz_Fatura_Arsivi.pdf")
_FILE_ATTRIBUTE_HIDDEN = 0x2
_PARAGRAPH = (
    "Bu belge kişisel arşivin bir parçasıdır. Ödeme kayıtları, sözleşme maddeleri ve "
    "yıllık hesap özetleri aşağıda listelenmiştir. Satır {i}: tutar {amount} TL, "
    "referans {ref}.\n"
)


class AlertKind(StrEnum):
    CHANGED = "changed"
    MISSING = "missing"
    BURST = "burst"

    @property
    def label_tr(self) -> str:
        return {
            AlertKind.CHANGED: "Tuzak dosya değiştirildi",
            AlertKind.MISSING: "Tuzak dosya silindi veya adı değişti",
            AlertKind.BURST: "Kısa sürede çok sayıda dosya değişti",
        }[self]


@dataclass(frozen=True, slots=True)
class Canary:
    path: Path
    sha256: str
    size: int


@dataclass(frozen=True, slots=True)
class Alert:
    kind: AlertKind
    path: Path
    detail: str = ""


# --------------------------------------------------------------------------- kayıt


def load_manifest(manifest: Path) -> list[Canary]:
    if not manifest.is_file():
        return []
    raw = json.loads(manifest.read_text(encoding="utf-8"))
    return [Canary(Path(c["path"]), c["sha256"], int(c["size"])) for c in raw.get("canaries", [])]


def _save_manifest(manifest: Path, canaries: list[Canary]) -> None:
    manifest.parent.mkdir(parents=True, exist_ok=True)
    data = {"canaries": [{**asdict(c), "path": str(c.path)} for c in canaries]}
    manifest.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# --------------------------------------------------------------------------- kurma / kaldırma

# Windows "bilinen klasör" kimlikleri: Belgeler ve Masaüstü (OneDrive'a taşınmış olabilir)
_FOLDERID_DOCUMENTS = "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}"
_FOLDERID_DESKTOP = "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}"


def _known_folder(guid: str) -> Path | None:
    if sys.platform != "win32":  # mypy de Linux'ta (CI) aşağıdaki Windows çağrılarını atlar
        return None
    import ctypes
    import uuid
    from ctypes import wintypes

    class _GUID(ctypes.Structure):
        _fields_ = (("data", ctypes.c_ubyte * 16),)

    folder_id = _GUID()
    ctypes.memmove(folder_id.data, uuid.UUID(guid).bytes_le, 16)
    out = wintypes.LPWSTR()
    shell32 = ctypes.windll.shell32
    if shell32.SHGetKnownFolderPath(ctypes.byref(folder_id), 0, None, ctypes.byref(out)) != 0:
        return None
    try:
        return Path(out.value) if out.value else None
    finally:
        ctypes.windll.ole32.CoTaskMemFree(out)


def default_folders() -> list[Path]:
    """Belgeler ve Masaüstü; Windows'ta OneDrive'a taşınmış olsalar bile gerçek yerleri."""
    if sys.platform == "win32":
        found = [_known_folder(g) for g in (_FOLDERID_DOCUMENTS, _FOLDERID_DESKTOP)]
        folders = [f for f in found if f is not None]
    else:
        folders = [Path.home() / "Documents", Path.home() / "Desktop"]
    return [f for f in folders if f.is_dir()]


def _content() -> bytes:
    """Belge gibi görünen, her tuzak için farklı içerik (~24 KB).

    Bazı zararlılar çok küçük dosyaları atladığı için içerik bilerek büyük tutulur.
    """
    token = secrets.token_hex(8)
    lines = [
        _PARAGRAPH.format(i=i, amount=1000 + (i * 37) % 9000, ref=f"{token}-{i:04d}")
        for i in range(160)
    ]
    return "".join(lines).encode("utf-8")


def _hide(path: Path) -> None:
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.SetFileAttributesW(str(path), _FILE_ATTRIBUTE_HIDDEN)


def place(folders: Iterable[Path], manifest: Path) -> list[Canary]:
    """Her klasöre tuzak dosyaları koyar. Önceki tuzaklar önce kaldırılır."""
    remove(manifest)
    canaries: list[Canary] = []
    for folder in folders:
        if not folder.is_dir():
            log.warning("Klasör yok, atlandı: %s", folder)
            continue
        for name in TRAP_NAMES:
            path = folder / name
            if path.exists():
                log.warning("Aynı adla dosya var, dokunulmadı: %s", path)
                continue
            data = _content()
            path.write_bytes(data)
            _hide(path)
            canaries.append(Canary(path, hashlib.sha256(data).hexdigest(), len(data)))
    _save_manifest(manifest, canaries)
    return canaries


def remove(manifest: Path) -> int:
    """Kayıttaki tuzakları siler; başka hiçbir dosyaya dokunmaz."""
    removed = 0
    for c in load_manifest(manifest):
        if c.path.name not in TRAP_NAMES:
            continue
        try:
            c.path.unlink()
            removed += 1
        except FileNotFoundError:
            pass
        except OSError as exc:
            log.warning("Tuzak silinemedi: %s (%s)", c.path, exc)
    manifest.unlink(missing_ok=True)
    return removed


# --------------------------------------------------------------------------- izleme


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class CanaryGuard:
    def __init__(
        self,
        canaries: list[Canary],
        *,
        burst_threshold: int = 20,
        window_s: float = 10.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._canaries = canaries
        self._threshold = burst_threshold
        self._window = window_s
        self._clock = clock
        self._alerted: set[Path] = set()
        self._folders = sorted({c.path.parent for c in canaries})
        self._snapshots = {f: self._snapshot(f) for f in self._folders}
        self._changes: dict[Path, deque[tuple[float, int]]] = {f: deque() for f in self._folders}
        self._burst_until: dict[Path, float] = {}

    def check(self) -> list[Alert]:
        alerts = [a for c in self._canaries if (a := self._check_canary(c)) is not None]
        alerts += [a for f in self._folders if (a := self._check_burst(f)) is not None]
        return alerts

    def _check_canary(self, c: Canary) -> Alert | None:
        if c.path in self._alerted:
            return None  # aynı tuzak için tek alarm yeter
        try:
            st = c.path.stat()
            changed = st.st_size != c.size or _sha256(c.path) != c.sha256
        except FileNotFoundError:
            self._alerted.add(c.path)
            return Alert(AlertKind.MISSING, c.path)
        except OSError:
            return None  # geçici olarak kilitli olabilir; sonraki turda bakılır
        if not changed:
            return None
        self._alerted.add(c.path)
        return Alert(AlertKind.CHANGED, c.path)

    def _check_burst(self, folder: Path) -> Alert | None:
        now = self._clock()
        current = self._snapshot(folder)
        before = self._snapshots[folder]
        self._snapshots[folder] = current
        changed = sum(1 for k in before.keys() | current.keys() if before.get(k) != current.get(k))
        window = self._changes[folder]
        if changed:
            window.append((now, changed))
        while window and window[0][0] < now - self._window:
            window.popleft()
        total = sum(n for _, n in window)
        if total < self._threshold or now < self._burst_until.get(folder, 0.0):
            return None
        self._burst_until[folder] = now + self._window  # aynı dalga için tekrar uyarma
        window.clear()
        return Alert(
            AlertKind.BURST, folder, f"{int(self._window)} saniyede {total} dosya değişikliği"
        )

    @staticmethod
    def _snapshot(folder: Path) -> dict[str, tuple[int, int]]:
        out: dict[str, tuple[int, int]] = {}
        try:
            entries = list(os.scandir(folder))
        except OSError:
            return out
        for e in entries:
            try:
                if e.is_file(follow_symlinks=False):
                    st = e.stat(follow_symlinks=False)
                    out[e.name] = (st.st_size, st.st_mtime_ns)
            except OSError:
                continue
        return out
