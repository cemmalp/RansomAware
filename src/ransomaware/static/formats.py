"""Windows programı (PE) olmayan dosyaların biçim denetimi.

Makine öğrenmesi modeli yalnızca PE dosyalarıyla eğitildiği için diğer türler burada
açık kurallarla incelenir. Dosya türü adına değil içeriğine göre belirlenir; içerik yalnızca
okunur, hiçbir zaman çalıştırılmaz veya bir programla açılmaz.

* ``passive``  : resim, ses, video, düz metin. Kendi başına komut çalıştıramaz.
* ``document`` : PDF, Office, RTF, HTML. Makro gibi etkin içerik taşıyabilir.
* ``script``   : açılınca işlem yapabilen dosya. Yalnızca her satırı zararsız olduğu bilinen
  basit dosyalara "güvenli" denebilir (bkz. ``scripts.py``).
* ``archive``  : içindekiler ``ransomaware.archive`` tarafından ayrıca incelenir.
"""

from __future__ import annotations

import io
import re
import zipfile
import zlib
from pathlib import PurePosixPath, PureWindowsPath

from ransomaware.domain import FileFormat, Finding, FormatCategory, Severity
from ransomaware.static.scripts import is_harmless_script


def _exts(names: str) -> frozenset[str]:
    return frozenset(names.split())


_TEXT_EXT = _exts(
    ".txt .md .csv .tsv .log .json .jsonl .xml .yml .yaml .toml .ini .cfg .conf .srt .tex .css"
    " .sql .c .h .cpp .hpp .cs .java .kt .dart .go .rs .ts .swift .lock .gitignore"
)
_SCRIPT_EXT = _exts(
    ".bat .cmd .ps1 .psm1 .vbs .vbe .js .jse .wsf .wsh .hta .sh .py .pyw .reg .inf .scf .url"
    " .lnk .rb .pl .php .jar .desktop"
)
# Metin gibi görünse de açılınca işlem yapabilen veya başka araçlarca çalıştırılan türler
_ACTIVE_EXT = _exts(
    ".psd1 .ps1xml .psc1 .cdxml .fsx .csx .lua .tcl .ahk .au3 .r .jl .bas .cls .frm .command .bash"
    " .zsh .ksh .csh .fish .application .appinstaller .msc .rdp .theme .themepack .iqy .oqy .rqy"
    " .dqy .slk .odc .jnlp .job .vsto .website .sct .wsc .gadget .hlp .mof .xsl .xslt .ipynb .asp"
    " .aspx .ashx .asax .cshtml .vbhtml .jsp .csproj .vbproj .fsproj .vcxproj .proj .props"
    " .targets .sln .gradle .kts .groovy .cmake .mk"
)
_PROGRAM_EXT = _exts(".exe .dll .scr .com .msi .sys .cpl .ocx .drv .pif .apk")
_WEB_EXT = _exts(".html .htm .xhtml .svg .mht")
_DECOY_EXT = _exts(
    ".pdf .doc .docx .xls .xlsx .ppt .pptx .rtf .txt .csv .jpg .jpeg .png .gif .bmp .webp"
    " .mp3 .mp4 .zip .rar"
)
_MACRO_EXT = _exts(".docm .dotm .xlsm .xltm .xlam .pptm .potm .ppam .ppsm")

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

# Sıkıştırılmış içerik açılırken toplam bellek sınırı (zip/zlib bombalarına karşı)
_MAX_INFLATED = 64 * 1024 * 1024
_MAX_ZIP_ENTRIES = 20_000
# Metnin kurallarla taranan kısmı; bundan uzun dosyalar eksiksiz incelenmiş sayılmaz
_MAX_SCRIPT_CHARS = 2_000_000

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
    fmt, findings = _dispatch(data, _extension(name), named=bool(name))
    if fmt.category in {FormatCategory.PASSIVE, FormatCategory.DOCUMENT} and contains_pe(data):
        findings.append(
            _finding(
                "embedded_program",
                Severity.HIGH,
                "Dosyanın içine gizlenmiş bir Windows programı var",
            )
        )
    return fmt, findings + name_findings(name, is_pe=False)


def is_active_name(name: str) -> bool:
    """Uzantısına göre açılınca çalışabilen dosya mı?"""
    ext = _extension(name)
    return ext in _PROGRAM_EXT | _SCRIPT_EXT | _ACTIVE_EXT or ext.endswith("-ms")


def is_zip_archive(fmt: FileFormat | None) -> bool:
    return fmt is not None and fmt.label == _ZIP_LABEL


def name_findings(name: str | None, *, is_pe: bool) -> list[Finding]:
    """Dosyayı olduğundan farklı gösteren adlandırma hileleri."""
    if not name:
        return []
    out: list[Finding] = []
    suffixes = [s.lower() for s in PureWindowsPath(name).suffixes]
    disguised = is_pe and bool(suffixes) and suffixes[-1] in _DECOY_EXT
    double = (
        len(suffixes) >= 2
        and suffixes[-1] in _PROGRAM_EXT | _SCRIPT_EXT
        and suffixes[-2] in _DECOY_EXT
    )
    if disguised or double:
        out.append(
            _finding(
                "disguised_name",
                Severity.HIGH,
                "Dosya adı, programı belge veya resim gibi gösteriyor",
                category="disguise",
            )
        )
    if "\u202e" in name:
        out.append(
            _finding(
                "reversed_name",
                Severity.HIGH,
                "Dosya adında uzantıyı gizleyen görünmez karakter var",
                category="disguise",
            )
        )
    return out


def contains_pe(data: bytes) -> bool:
    """Verinin herhangi bir yerinde geçerli bir PE başlığı olup olmadığını arar."""
    i = data.find(b"MZ")
    while i != -1:
        offset = int.from_bytes(data[i + 0x3C : i + 0x40], "little")
        if 0x40 <= offset <= 0x1000 and data[i + offset : i + offset + 4] == b"PE\x00\x00":
            return True
        i = data.find(b"MZ", i + 2)
    return False


# --------------------------------------------------------------------------- tür seçimi


def _dispatch(data: bytes, ext: str, *, named: bool) -> tuple[FileFormat, list[Finding]]:
    # Bu uzantılarla açılan dosya, içeriği neye benzerse benzesin çalıştırılır.
    if (
        ext in _SCRIPT_EXT | _ACTIVE_EXT
        or ext.endswith("-ms")
        or data.startswith((_LNK_MAGIC, b"#!"))
    ):
        return _script(data, ext)
    if not data:
        return _fmt("Boş dosya", FormatCategory.PASSIVE), []
    if ext in _PROGRAM_EXT:
        return _fmt("Bozuk veya tanınmayan program", FormatCategory.UNKNOWN), []
    if b"%PDF-" in data[:1024]:
        return _pdf(data)
    if data.startswith(b"PK\x03\x04"):
        return _zip(data)
    if data.startswith(_OLE_MAGIC):
        return _ole(data)
    if data.startswith(b"{\\rtf"):
        return _rtf(data)
    for magic, label in _ARCHIVE_MAGIC:
        if data.startswith(magic):
            return _fmt(label, FormatCategory.ARCHIVE), []
    if media := _media_label(data):
        findings = []
        if zipfile.is_zipfile(io.BytesIO(data)):
            findings.append(
                _finding(
                    "appended_archive", Severity.MEDIUM, "Dosyanın sonuna gizli arşiv eklenmiş"
                )
            )
        return _fmt(media, FormatCategory.PASSIVE), findings

    text = _decode_text(data)
    if text is None:
        return _fmt("Tanınmayan dosya türü", FormatCategory.UNKNOWN), []
    if ext in _WEB_EXT or re.search(r"<(?:!doctype\s+html|html|svg)\b", text[:2048], re.I):
        return _web(text)
    # Adı bilinmeyen metin bir komut dosyası da olabilir; düz metin sayılmaz.
    if not named:
        return _fmt("Adı bilinmeyen metin", FormatCategory.UNKNOWN), []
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
            _finding(
                "ransom_note_text",
                Severity.HIGH,
                "Metin bir fidye notuna benziyor",
                category="ransom_note",
                evidence=phrases,
            )
        )
    if ext in {".csv", ".tsv"} and re.search(r"(?:^|[,;\t\"])[=+\-@]\s*\w+\|'", text, re.M):
        findings.append(
            _finding("csv_command", Severity.HIGH, "Tablo açılırken komut çalıştıran hücre var")
        )
    if not ext or ext in _TEXT_EXT:
        return _fmt("Metin dosyası", FormatCategory.PASSIVE), findings

    # Uzantı listede yok: Windows'un çalıştırdığı bilinen bir tür değil, ama hangi programın
    # açacağı da bilinmiyor. İçinde komut izi varsa temiz sayılmaz.
    commands = _command_findings(text)
    if commands:
        findings.append(
            _finding("commands_in_text", Severity.LOW, "Metnin içinde riskli komutlar geçiyor")
        )
    inspected = not commands and len(text) <= _MAX_SCRIPT_CHARS
    return _fmt(
        f"Metin dosyası ({ext[:12]})", FormatCategory.PASSIVE, inspected=inspected
    ), findings


def _web(text: str) -> tuple[FileFormat, list[Finding]]:
    active = re.search(
        r"<script|javascript:|vbscript:|<iframe|<object|<embed|<form|http-equiv|\son\w+\s*=",
        text,
        re.I,
    )
    if not active:
        return _fmt("Web sayfası", FormatCategory.DOCUMENT), []
    return (
        _fmt("Web sayfası", FormatCategory.DOCUMENT, inspected=False),
        [_finding("web_active_content", Severity.LOW, "Sayfa açıldığında çalışan kod içeriyor")],
    )


def _rtf(data: bytes) -> tuple[FileFormat, list[Finding]]:
    findings = []
    if re.search(rb"\\obj(?:data|update|ocx|autlink)", data):
        findings.append(
            _finding(
                "embedded_object", Severity.MEDIUM, "Belgeye gömülü çalıştırılabilir nesne var"
            )
        )
    return _fmt("RTF belgesi", FormatCategory.DOCUMENT), findings


def _ole(data: bytes) -> tuple[FileFormat, list[Finding]]:
    """Eski Office (.doc/.xls/.ppt) ve MSI. Tam ayrıştırılmadığı için "güvenli" denmez."""
    findings = []
    if "_VBA_PROJECT".encode("utf-16-le") in data:
        findings.append(_macro_finding())
    fmt = _fmt("Eski biçimli Office veya kurulum dosyası", FormatCategory.DOCUMENT, inspected=False)
    return fmt, findings


def _pdf(data: bytes) -> tuple[FileFormat, list[Finding]]:
    outside, streams, complete = _split_pdf(data)
    # PDF adları "/J#61vaScript" gibi kaçışlarla gizlenebilir.
    body = re.sub(rb"#([0-9a-fA-F]{2})", lambda m: bytes([int(m[1], 16)]), outside)

    def has(*names: bytes) -> bool:
        return any(re.search(rb"/" + n + rb"(?![A-Za-z0-9])", body) for n in names)

    findings = []
    if has(b"JavaScript", b"JS"):
        findings.append(
            _finding("pdf_javascript", Severity.MEDIUM, "PDF açıldığında çalışabilen kod içeriyor")
        )
    if has(b"Launch"):
        findings.append(
            _finding("pdf_launch", Severity.HIGH, "PDF başka bir program başlatmaya çalışıyor")
        )
    if has(b"EmbeddedFile", b"EmbeddedFiles"):
        findings.append(_finding("pdf_attachment", Severity.MEDIUM, "PDF içine başka dosya gömülü"))
    if any(contains_pe(s) for s in streams):
        findings.append(
            _finding(
                "embedded_program",
                Severity.HIGH,
                "Dosyanın içine gizlenmiş bir Windows programı var",
            )
        )
    inspected = complete and not has(b"Encrypt")
    return _fmt("PDF belgesi", FormatCategory.DOCUMENT, inspected=inspected), findings


_STREAM_START = re.compile(rb"stream\r?\n")


def _split_pdf(data: bytes) -> tuple[bytes, list[bytes], bool]:
    """Nesne sözlüklerini akışlardan ayırır; sıkıştırılmış nesne akışlarını sözlüklere katar."""
    outside: list[bytes] = []
    streams: list[bytes] = []
    budget = _MAX_INFLATED
    complete = True
    pos = 0
    while m := _STREAM_START.search(data, pos):
        end = data.find(b"endstream", m.end())
        if end == -1:
            complete = False
            break
        header = data[pos : m.start()]
        outside.append(header)
        pos = end + len(b"endstream")
        dictionary = header[header.rfind(b"obj") :]
        is_objects = b"ObjStm" in dictionary
        raw = data[m.end() : end]
        if b"FlateDecode" in dictionary:
            try:
                raw = zlib.decompressobj().decompress(raw, budget + 1)
            except zlib.error:
                complete = complete and not is_objects
                continue
            budget -= len(raw)
            if budget < 0:
                complete = False
                break
        elif is_objects and b"/Filter" in dictionary:
            complete = False
        if is_objects:
            outside.append(raw)
        else:
            streams.append(raw)
    outside.append(data[pos:])
    return b"\n".join(outside), streams, complete


def _zip(data: bytes) -> tuple[FileFormat, list[Finding]]:
    archive = _fmt(_ZIP_LABEL, FormatCategory.ARCHIVE)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
            if len(infos) > _MAX_ZIP_ENTRIES:
                return archive, []
            names = {i.filename for i in infos}
            if "[Content_Types].xml" in names and any(
                n.startswith(("word/", "xl/", "ppt/")) for n in names
            ):
                return _ooxml(zf, infos)
    except (zipfile.BadZipFile, NotImplementedError, OSError):
        return archive, []

    findings = []
    if any(name_findings(PurePosixPath(n).name, is_pe=False) for n in names):
        findings.append(
            _finding(
                "archived_disguise",
                Severity.HIGH,
                "Arşivde belge gibi gösterilen bir program var",
                category="disguise",
            )
        )
    elif any(_extension(n) in _PROGRAM_EXT | _SCRIPT_EXT for n in names):
        findings.append(
            _finding("archived_program", Severity.LOW, "Arşivin içinde çalıştırılabilir dosya var")
        )
    return archive, findings


def _ooxml(zf: zipfile.ZipFile, infos: list[zipfile.ZipInfo]) -> tuple[FileFormat, list[Finding]]:
    findings: list[Finding] = []
    inspected = not any(i.flag_bits & 0x1 for i in infos)
    names = [i.filename.lower() for i in infos]

    if any(
        n.endswith("vbaproject.bin") or "/macrosheets/" in n or _extension(n) in _MACRO_EXT
        for n in names
    ):
        findings.append(_macro_finding())
    if any("/activex/" in n for n in names):
        findings.append(_finding("office_activex", Severity.MEDIUM, "Belgede ActiveX denetimi var"))
    if any("/embeddings/" in n and n.endswith(".bin") for n in names):
        # Matematik denklemleri de böyle saklanır; tek başına tehlike işareti değildir.
        findings.append(_finding("embedded_object", Severity.LOW, "Belgede gömülü nesne var"))
        inspected = False

    remote = dde = False
    budget = _MAX_INFLATED
    for info in infos:
        if not inspected or not info.filename.lower().endswith((".rels", ".xml")):
            continue
        with zf.open(info) as fh:
            try:
                content = fh.read(budget + 1)
            except (zipfile.BadZipFile, zlib.error, EOFError):
                inspected = False
                break
        budget -= len(content)
        if budget < 0:
            inspected = False
            break
        if info.filename.lower().endswith(".rels"):
            remote = remote or any(
                re.search(rb"TargetMode\s*=\s*[\"']External", tag, re.I)
                and re.search(rb"/(?:attachedTemplate|oleObject|frame|subDocument)[\"']", tag, re.I)
                for tag in re.findall(rb"<Relationship\b[^>]*>", content, re.I)
            )
        else:
            dde = dde or bool(
                re.search(rb"<(?:w:)?instrText[^>]*>\s*DDE(?:AUTO)?\b|<(?:x:)?ddeLink\b", content)
            )
    if remote:
        findings.append(
            _finding(
                "remote_template", Severity.HIGH, "Belge açılırken internetten içerik yüklüyor"
            )
        )
    if dde:
        findings.append(
            _finding("office_dde", Severity.HIGH, "Belge açılırken başka program çalıştırabiliyor")
        )
    return _fmt("Office belgesi", FormatCategory.DOCUMENT, inspected=inspected), findings


_SCRIPT_RULES: tuple[tuple[str, Severity, str, re.Pattern[str]], ...] = (
    (
        "encoded_command",
        Severity.MEDIUM,
        "Komutlar okunmasın diye gizlenmiş",
        re.compile(r"-e(?:nc|ncodedcommand)?\s+[a-z0-9+/=]{40,}|frombase64string", re.I),
    ),
    (
        "security_tampering",
        Severity.HIGH,
        "Windows güvenlik korumasını kapatmaya çalışıyor",
        re.compile(
            r"set-mppreference[^\n]*(?:-disable|-exclusion)|disableantispyware"
            r"|advfirewall[^\n]*state\s+off",
            re.I,
        ),
    ),
    (
        "destructive_command",
        Severity.HIGH,
        "Dosyaları topluca silen komut içeriyor",
        re.compile(
            r"\b(?:del|erase|rd|rmdir)\b[^\n]*/s[^\n]*(?:[a-z]:\\|%systemdrive%|%userprofile%)"
            r"|\bformat\s+[a-z]:|\bcipher\s+/w",
            re.I,
        ),
    ),
)


_DOWNLOAD = re.compile(
    r"downloadstring|downloadfile|invoke-webrequest|\biwr\b|\bcurl\b|\bwget\b|bitsadmin"
    r"|certutil[^\n]*urlcache",
    re.I,
)
_EXECUTE = re.compile(
    r"\biex\b|invoke-expression|start-process|\bstart\s|wscript\.shell|\|\s*(?:ba)?sh\b", re.I
)


def _script(data: bytes, ext: str) -> tuple[FileFormat, list[Finding]]:
    label = "Kısayol dosyası" if data.startswith(_LNK_MAGIC) or ext == ".lnk" else "Komut dosyası"
    text = _decode_text(data) or data.replace(b"\x00", b"").decode("latin-1")
    harmless = is_harmless_script(data, ext)
    return _fmt(label, FormatCategory.SCRIPT, inspected=harmless), _command_findings(text)


def _command_findings(text: str) -> list[Finding]:
    text = text[:_MAX_SCRIPT_CHARS]
    findings = [
        _finding(key, severity, description)
        for key, severity, description, pattern in _SCRIPT_RULES
        if pattern.search(text)
    ]
    if _DOWNLOAD.search(text) and _EXECUTE.search(text):
        findings.append(
            _finding("download_execute", Severity.HIGH, "İnternetten dosya indirip çalıştırıyor")
        )
    return findings


# --------------------------------------------------------------------------- yardımcılar


def _extension(name: str | None) -> str:
    if not name:
        return ""
    base = PureWindowsPath(name).name
    # ".gitignore" gibi adlarda ``suffix`` boştur; adın tamamı uzantı sayılır.
    return (PureWindowsPath(base).suffix or (base if base.startswith(".") else "")).lower()


def _fmt(label: str, category: FormatCategory, *, inspected: bool = True) -> FileFormat:
    readable = category not in {FormatCategory.ARCHIVE, FormatCategory.UNKNOWN}
    return FileFormat(label=label, category=category, inspected=inspected and readable)


def _macro_finding() -> Finding:
    return _finding("office_macro", Severity.MEDIUM, "Belge makro (çalıştırılabilir kod) içeriyor")


def _finding(
    key: str,
    severity: Severity,
    description: str,
    *,
    category: str | None = None,
    evidence: list[str] | None = None,
) -> Finding:
    return Finding(
        id=f"S-{key}",
        source="static",
        category=category or key,
        severity=severity,
        description=description,
        evidence=evidence or [],
    )
