"""Windows programı (PE) olmayan dosyaların biçim denetimi.

Makine öğrenmesi modeli yalnızca PE dosyalarıyla eğitildiği için diğer türler burada
açık kurallarla incelenir. Dosya türü adına değil içeriğine göre belirlenir; içerik yalnızca
okunur, hiçbir zaman çalıştırılmaz veya bir programla açılmaz.

* ``passive``  : resim, ses, video, düz metin. Kendi başına komut çalıştıramaz.
* ``document`` : PDF, Office, RTF, HTML. Makro gibi etkin içerik taşıyabilir.
* ``script``   : açılınca işlem yapabilen dosya. Yalnızca her satırı zararsız olduğu bilinen basit
  dosyalara (bkz. ``scripts.py``) veya riskli yeteneği olmayan koda (bkz. ``code.py``) "güvenli"
  denebilir.
* ``archive``  : içindekiler ``ransomaware.archive`` tarafından ayrıca incelenir.
"""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import PurePosixPath, PureWindowsPath

from ransomaware.domain import FileFormat, Finding, FormatCategory, Severity
from ransomaware.static.code import (
    is_clean_compiled_python,
    is_clean_js_module,
    is_clean_python,
)
from ransomaware.static.common import (
    ACTIVE_EXT,
    DECOY_EXT,
    PROGRAM_EXT,
    SCRIPT_EXT,
    TEXT_EXT,
    WEB_EXT,
    contains_pe,
    extension,
    make_finding,
    make_format,
)
from ransomaware.static.documents import (
    inspect_ole,
    inspect_ooxml,
    inspect_pdf,
    inspect_rtf,
    inspect_web,
)
from ransomaware.static.git_data import git_label
from ransomaware.static.scripts import MAX_SCRIPT_CHARS, command_findings, is_harmless_script

_PASSIVE_MAGIC: tuple[tuple[bytes, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", "PNG resmi"),
    (b"\xff\xd8\xff", "JPEG resmi"),
    (b"GIF87a", "GIF resmi"),
    (b"GIF89a", "GIF resmi"),
    (b"\x00\x00\x01\x00", "Simge dosyası"),
    (b"ID3", "MP3 ses dosyası"),
    (b"fLaC", "FLAC ses dosyası"),
    (b"OggS", "OGG ses dosyası"),
    (b"\x1aE\xdf\xa3", "Video dosyası"),
    (b"\x00\x00\x02\x00", "İmleç dosyası"),
    (b"II*\x00", "TIFF resmi"),
    (b"MM\x00*", "TIFF resmi"),
    (b"8BPS", "Photoshop dosyası"),
    (b"\x00\x01\x00\x00\x00", "Yazı tipi"),
    (b"OTTO", "Yazı tipi"),
    (b"ttcf", "Yazı tipi"),
    (b"wOFF", "Yazı tipi"),
    (b"wOF2", "Yazı tipi"),
    (b"SQLite format 3\x00", "Veritabanı"),
    (b"\xde\x12\x04\x95", "Çeviri dosyası"),
    (b"Microsoft C/C++ MSF 7.00", "Hata ayıklama verisi"),
)
_ARCHIVE_MAGIC: tuple[tuple[bytes, str], ...] = (
    (b"Rar!\x1a\x07", "RAR arşivi"),
    (b"7z\xbc\xaf\x27\x1c", "7-Zip arşivi"),
    (b"\x1f\x8b", "GZIP arşivi"),
    (b"BZh", "BZIP2 arşivi"),
    (b"\xfd7zXZ\x00", "XZ arşivi"),
    (b"MSCF", "CAB arşivi"),
)
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_LNK_MAGIC = b"L\x00\x00\x00\x01\x14\x02\x00"

_MAX_ZIP_ENTRIES = 20_000

_NOTE_PHRASES = (
    "files have been encrypted",
    "files are encrypted",
    "restore your files",
    "decryptor",
    "decryption key",
    "tor browser",
    ".onion",
    "bitcoin",
    "monero",
)
_MIN_NOTE_PHRASES = 3
_ZIP_LABEL = "ZIP arşivi"


def inspect_format(data: bytes, name: str | None = None) -> tuple[FileFormat, list[Finding]]:
    """PE olmayan bir dosyanın türünü ve etkin içerik bulgularını döndürür."""
    if label := git_label(data, name):
        return make_format(label, FormatCategory.PASSIVE), []
    fmt, findings = _dispatch(data, extension(name), named=bool(name))
    if fmt.category in {FormatCategory.PASSIVE, FormatCategory.DOCUMENT} and contains_pe(data):
        findings.append(
            make_finding(
                "embedded_program",
                Severity.HIGH,
                "Dosyanın içine gizlenmiş bir Windows programı var",
            )
        )
    return fmt, findings + name_findings(name, is_pe=False)


def is_zip_archive(fmt: FileFormat | None) -> bool:
    return fmt is not None and fmt.label == _ZIP_LABEL


def name_findings(name: str | None, *, is_pe: bool) -> list[Finding]:
    """Dosyayı olduğundan farklı gösteren adlandırma hileleri."""
    if not name:
        return []
    out: list[Finding] = []
    suffixes = [s.lower() for s in PureWindowsPath(name).suffixes]
    disguised = is_pe and bool(suffixes) and suffixes[-1] in DECOY_EXT
    double = (
        len(suffixes) >= 2
        and suffixes[-1] in PROGRAM_EXT | SCRIPT_EXT
        and suffixes[-2] in DECOY_EXT
    )
    if disguised or double:
        out.append(
            make_finding(
                "disguised_name",
                Severity.HIGH,
                "Dosya adı, programı belge veya resim gibi gösteriyor",
                category="disguise",
            )
        )
    if "\u202e" in name:
        out.append(
            make_finding(
                "reversed_name",
                Severity.HIGH,
                "Dosya adında uzantıyı gizleyen görünmez karakter var",
                category="disguise",
            )
        )
    return out


# --------------------------------------------------------------------------- tür seçimi


def _dispatch(data: bytes, ext: str, *, named: bool) -> tuple[FileFormat, list[Finding]]:
    # Bu uzantılarla açılan dosya, içeriği neye benzerse benzesin çalıştırılır.
    if (
        ext in SCRIPT_EXT | ACTIVE_EXT
        or ext.endswith("-ms")
        or data.startswith((_LNK_MAGIC, b"#!"))
    ):
        return _script(data, ext)
    if ext in {".pyc", ".pyo"}:
        return make_format(
            "Derlenmiş Python dosyası",
            FormatCategory.SCRIPT,
            inspected=is_clean_compiled_python(data),
        ), []
    if not data:
        return make_format("Boş dosya", FormatCategory.PASSIVE), []
    if ext in PROGRAM_EXT:
        return make_format("Bozuk veya tanınmayan program", FormatCategory.UNKNOWN), []
    if b"%PDF-" in data[:1024]:
        return inspect_pdf(data)
    if data.startswith(b"PK\x03\x04"):
        return _zip(data)
    if data.startswith(_OLE_MAGIC):
        return inspect_ole(data)
    if data.startswith(b"{\\rtf"):
        return inspect_rtf(data)
    for magic, label in _ARCHIVE_MAGIC:
        if data.startswith(magic):
            return make_format(label, FormatCategory.ARCHIVE), []
    if media := _media_label(data):
        findings = []
        if zipfile.is_zipfile(io.BytesIO(data)):
            findings.append(
                make_finding(
                    "appended_archive", Severity.MEDIUM, "Dosyanın sonuna gizli arşiv eklenmiş"
                )
            )
        return make_format(media, FormatCategory.PASSIVE), findings

    text = _decode_text(data)
    if text is None:
        return make_format("Tanınmayan dosya türü", FormatCategory.UNKNOWN), []
    if ext in WEB_EXT or re.search(r"<(?:!doctype\s+html|html|svg)\b", text[:2048], re.I):
        return inspect_web(text)
    # Adı bilinmeyen metin bir komut dosyası da olabilir; düz metin sayılmaz.
    if not named:
        return make_format("Adı bilinmeyen metin", FormatCategory.UNKNOWN), []
    return _plain_text(text, ext)


def _media_label(data: bytes) -> str | None:
    for magic, label in _PASSIVE_MAGIC:
        if data.startswith(magic):
            return label
    if data[:4] == b"RIFF":
        return {b"WEBP": "WebP resmi", b"WAVE": "WAV ses dosyası", b"AVI ": "Video dosyası"}.get(
            data[8:12]
        )
    if data[:2] == b"BM" and int.from_bytes(data[2:6], "little") == len(data):
        return "BMP resmi"
    if data[4:8] == b"ftyp":
        return "Video veya fotoğraf dosyası"
    if data[:1] == b"\xff" and len(data) > 1 and data[1] in {0xFB, 0xF3, 0xF2}:
        return "MP3 ses dosyası"
    return None


def _decode_text(data: bytes) -> str | None:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            return None
    if re.search(rb"[\x00-\x08\x0e-\x1a\x1c-\x1f]", data):
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1254", errors="replace")


# --------------------------------------------------------------------------- türe özgü denetimler


def _plain_text(text: str, ext: str) -> tuple[FileFormat, list[Finding]]:
    findings = []
    lowered = text.lower()
    phrases = [p for p in _NOTE_PHRASES if p in lowered]
    if len(phrases) >= _MIN_NOTE_PHRASES:
        findings.append(
            make_finding(
                "ransom_note_text",
                Severity.HIGH,
                "Metin bir fidye notuna benziyor",
                category="ransom_note",
                evidence=phrases,
            )
        )
    if ext in {".csv", ".tsv"} and re.search(r"(?:^|[,;\t\"])[=+\-@]\s*\w+\|'", text, re.M):
        findings.append(
            make_finding("csv_command", Severity.HIGH, "Tablo açılırken komut çalıştıran hücre var")
        )
    if not ext or ext in TEXT_EXT:
        return make_format("Metin dosyası", FormatCategory.PASSIVE), findings

    # Uzantı listede yok: Windows'un çalıştırdığı bilinen bir tür değil, ama hangi programın
    # açacağı da bilinmiyor. İçinde komut izi varsa temiz sayılmaz.
    commands = command_findings(text)
    if commands:
        findings.append(
            make_finding("commands_in_text", Severity.LOW, "Metnin içinde riskli komutlar geçiyor")
        )
    inspected = not commands and len(text) <= MAX_SCRIPT_CHARS
    return make_format(
        f"Metin dosyası ({ext[:12]})", FormatCategory.PASSIVE, inspected=inspected
    ), findings


def _zip(data: bytes) -> tuple[FileFormat, list[Finding]]:
    archive = make_format(_ZIP_LABEL, FormatCategory.ARCHIVE)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
            if len(infos) > _MAX_ZIP_ENTRIES:
                return archive, []
            names = {i.filename for i in infos}
            if "[Content_Types].xml" in names and any(
                n.startswith(("word/", "xl/", "ppt/")) for n in names
            ):
                return inspect_ooxml(zf, infos)
    except (zipfile.BadZipFile, NotImplementedError, OSError):
        return archive, []

    findings = []
    if any(name_findings(PurePosixPath(n).name, is_pe=False) for n in names):
        findings.append(
            make_finding(
                "archived_disguise",
                Severity.HIGH,
                "Arşivde belge gibi gösterilen bir program var",
                category="disguise",
            )
        )
    elif any(extension(n) in PROGRAM_EXT | SCRIPT_EXT for n in names):
        findings.append(
            make_finding(
                "archived_program", Severity.LOW, "Arşivin içinde çalıştırılabilir dosya var"
            )
        )
    return archive, findings


def _script(data: bytes, ext: str) -> tuple[FileFormat, list[Finding]]:
    label = "Kısayol dosyası" if data.startswith(_LNK_MAGIC) or ext == ".lnk" else "Komut dosyası"
    text = _decode_text(data) or data.replace(b"\x00", b"").decode("latin-1")
    commands = command_findings(text)
    clean = is_harmless_script(data, ext) or (not commands and _is_clean_code(data, text, ext))
    return make_format(label, FormatCategory.SCRIPT, inspected=clean), commands


def _is_clean_code(data: bytes, text: str, ext: str) -> bool:
    if ext in {".py", ".pyw"}:
        return is_clean_python(data)
    return ext == ".js" and is_clean_js_module(text)
