"""Biçim denetimlerinin ortak parçaları: uzantı kümeleri, bulgu üretme ve gömülü program arama."""

from __future__ import annotations

from pathlib import PureWindowsPath

from ransomaware.domain import FileFormat, Finding, FormatCategory, Severity


def _exts(names: str) -> frozenset[str]:
    return frozenset(names.split())


TEXT_EXT = _exts(
    ".txt .md .csv .tsv .log .json .jsonl .xml .yml .yaml .toml .ini .cfg .conf .srt .tex .css"
    " .sql .c .h .cpp .hpp .cs .java .kt .dart .go .rs .ts .swift .lock .gitignore"
)
SCRIPT_EXT = _exts(
    ".bat .cmd .ps1 .psm1 .vbs .vbe .js .jse .wsf .wsh .hta .sh .py .pyw .reg .inf .scf .url"
    " .lnk .rb .pl .php .jar .desktop"
)
# Metin gibi görünse de açılınca işlem yapabilen veya başka araçlarca çalıştırılan türler
ACTIVE_EXT = _exts(
    ".psd1 .ps1xml .psc1 .cdxml .fsx .csx .lua .tcl .ahk .au3 .r .jl .bas .cls .frm .command .bash"
    " .zsh .ksh .csh .fish .application .appinstaller .msc .rdp .theme .themepack .iqy .oqy .rqy"
    " .dqy .slk .odc .jnlp .job .vsto .website .sct .wsc .gadget .hlp .mof .xsl .xslt .ipynb .asp"
    " .aspx .ashx .asax .cshtml .vbhtml .jsp .csproj .vbproj .fsproj .vcxproj .proj .props"
    " .targets .sln .gradle .kts .groovy .cmake .mk"
)
PROGRAM_EXT = _exts(".exe .dll .scr .com .msi .sys .cpl .ocx .drv .pif .apk")
WEB_EXT = _exts(".html .htm .xhtml .svg .mht")
DECOY_EXT = _exts(
    ".pdf .doc .docx .xls .xlsx .ppt .pptx .rtf .txt .csv .jpg .jpeg .png .gif .bmp .webp"
    " .mp3 .mp4 .zip .rar"
)
MACRO_EXT = _exts(".docm .dotm .xlsm .xltm .xlam .pptm .potm .ppam .ppsm")


def is_active_name(name: str) -> bool:
    """Uzantısına göre açılınca çalışabilen dosya mı?"""
    ext = extension(name)
    return ext in PROGRAM_EXT | SCRIPT_EXT | ACTIVE_EXT or ext.endswith("-ms")


def contains_pe(data: bytes) -> bool:
    """Verinin herhangi bir yerinde geçerli bir PE başlığı olup olmadığını arar."""
    i = data.find(b"MZ")
    while i != -1:
        offset = int.from_bytes(data[i + 0x3C : i + 0x40], "little")
        if 0x40 <= offset <= 0x1000 and data[i + offset : i + offset + 4] == b"PE\x00\x00":
            return True
        i = data.find(b"MZ", i + 2)
    return False


def extension(name: str | None) -> str:
    if not name:
        return ""
    base = PureWindowsPath(name).name
    # ".gitignore" gibi adlarda ``suffix`` boştur; adın tamamı uzantı sayılır.
    return (PureWindowsPath(base).suffix or (base if base.startswith(".") else "")).lower()


def make_format(label: str, category: FormatCategory, *, inspected: bool = True) -> FileFormat:
    readable = category not in {FormatCategory.ARCHIVE, FormatCategory.UNKNOWN}
    return FileFormat(label=label, category=category, inspected=inspected and readable)


def make_finding(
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
