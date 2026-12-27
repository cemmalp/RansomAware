"""Komut dosyaları: riskli komutları bulma ve açıkça zararsız olanları tanıma.

Tehlikeli komut aramak yetmez; saldırgan komutu gizleyebilir. Bu yüzden burada tersi yapılır:
yalnızca **her satırı** kısa bir izin listesine uyan dosya zararsız sayılır. Tanınmayan tek bir
satır bile varsa sonuç ``False`` olur ve dosya "belirsiz" kalır.
"""

from __future__ import annotations

import ast
import re

from ransomaware.domain import Finding, Severity
from ransomaware.static.common import make_finding

# Metnin kurallarla taranan kısmı; bundan uzun dosyalar eksiksiz incelenmiş sayılmaz
MAX_SCRIPT_CHARS = 2_000_000


def _re(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.I)


# Bir kural, aynı satırda sırayla geçmesi gereken parçalardan oluşur. Parçalar tek ifadede
# ``a[^\n]*b`` diye birleştirilmez: "a" binlerce kez tekrarlanınca arama karesel uzar ve
# hazırlanmış küçük bir dosya sunucuyu kilitleyebilir.
Chain = tuple[re.Pattern[str], ...]

_SCRIPT_RULES: tuple[tuple[str, Severity, str, tuple[Chain, ...]], ...] = (
    (
        "encoded_command",
        Severity.MEDIUM,
        "Komutlar okunmasın diye gizlenmiş",
        ((_re(r"-e(?:nc|ncodedcommand)?\s+[a-z0-9+/=]{40,}|frombase64string"),),),
    ),
    (
        "security_tampering",
        Severity.HIGH,
        "Windows güvenlik korumasını kapatmaya çalışıyor",
        (
            (_re(r"disableantispyware"),),
            (_re(r"set-mppreference"), _re(r"-disable|-exclusion")),
            (_re(r"advfirewall"), _re(r"state\s+off")),
        ),
    ),
    (
        "destructive_command",
        Severity.HIGH,
        "Dosyaları topluca silen komut içeriyor",
        (
            (_re(r"\bformat\s+[a-z]:|\bcipher\s+/w"),),
            (
                _re(r"\b(?:del|erase|rd|rmdir)\b"),
                _re(r"/s"),
                _re(r"[a-z]:\\|%systemdrive%|%userprofile%"),
            ),
        ),
    ),
)

_DOWNLOAD: tuple[Chain, ...] = (
    (_re(r"downloadstring|downloadfile|invoke-webrequest|\biwr\b|\bcurl\b|\bwget\b|bitsadmin"),),
    (_re(r"certutil"), _re(r"urlcache")),
)
_EXECUTE: tuple[Chain, ...] = (
    (_re(r"\biex\b|invoke-expression|start-process|\bstart\s|wscript\.shell|\|\s*(?:ba)?sh\b"),),
)


def _found(text: str, chains: tuple[Chain, ...]) -> bool:
    return any(_chain_found(text, chain) for chain in chains)


def _chain_found(text: str, chain: Chain) -> bool:
    """Parçalar aynı satırda sırayla geçiyor mu? Her satır parça başına bir kez okunur."""
    first, *rest = chain
    pos = 0
    while m := first.search(text, pos):
        line_end = text.find("\n", m.end())
        line_end = len(text) if line_end == -1 else line_end
        at = m.end()
        for part in rest:
            hit = part.search(text, at, line_end)
            if hit is None:
                break
            at = hit.end()
        else:
            return True
        pos = line_end
    return False


def command_findings(text: str) -> list[Finding]:
    text = text[:MAX_SCRIPT_CHARS]
    findings = [
        make_finding(key, severity, description)
        for key, severity, description, chains in _SCRIPT_RULES
        if _found(text, chains)
    ]
    if _found(text, _DOWNLOAD) and _found(text, _EXECUTE):
        findings.append(
            make_finding(
                "download_execute", Severity.HIGH, "İnternetten dosya indirip çalıştırıyor"
            )
        )
    return findings


# --------------------------------------------------------------------------- zararsız dosyalar

_MAX_BYTES = 200_000

# Yalnızca ekrana yazan, cmd.exe içindeki yerleşik komutlar. "&", "|", ">", "%" ve "^" başka
# komut çalıştırabildiği veya dosyaya yazabildiği için hiçbir satırda kabul edilmez.
_BATCH_LINE = re.compile(
    r"@?(?:echo(?:[ .:(][^&|<>%^!]*)?|rem(?: [^&|<>%^!]*)?|::[^&|<>%^!]*"
    r"|cls|pause|exit(?: /b)?(?: \d+)?"
    r"|title [^&|<>%^!]*|color [0-9a-f]{1,2})",
    re.I,
)
_POWERSHELL_LINE = re.compile(
    r"#(?!requires|>)[^\r\n]*|clear-host"
    r"|write-(?:host|output)(?: +(?:'[^'`$]*'|\"[^\"`$]*\"|[\w.!?,-]+))*",
    re.I,
)

# Python: dosya, ağ veya süreç işlemi yapamayan modüller
_PY_MODULES = frozenset({"math", "random", "time", "datetime", "__future__"})
_PY_FORBIDDEN = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "open",
        "getattr",
        "setattr",
        "delattr",
        "globals",
        "locals",
        "vars",
        "breakpoint",
        "help",
        "__import__",
        "__builtins__",
        "__loader__",
        "__spec__",
    }
)


def is_harmless_script(data: bytes, ext: str) -> bool:
    if len(data) > _MAX_BYTES:
        return False
    if ext in {".bat", ".cmd"}:
        return _all_lines(data, _BATCH_LINE)
    if ext == ".ps1":
        return _all_lines(data, _POWERSHELL_LINE)
    if ext in {".py", ".pyw"}:
        return _harmless_python(data)
    return False


def _all_lines(data: bytes, allowed: re.Pattern[str]) -> bool:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1254", errors="replace")
    lines = [line.strip(" \t") for line in re.split(r"[\r\n]", text)]
    # Kalan denetim karakterleri satırın göründüğünden farklı yorumlanmasına yol açabilir.
    return all(
        not line or (allowed.fullmatch(line) and not re.search(r"[\x00-\x08\x0b-\x1f]", line))
        for line in lines
    )


def _harmless_python(data: bytes) -> bool:
    try:
        tree = ast.parse(data)  # yalnızca ayrıştırır, çalıştırmaz
        nodes = list(ast.walk(tree))
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return False
    for node in nodes:
        match node:
            case ast.Import(names=names):
                if any(a.name not in _PY_MODULES for a in names):
                    return False
            case ast.ImportFrom(module=module, names=names, level=level):
                private = any(a.name.startswith("_") or a.name == "*" for a in names)
                if level or module not in _PY_MODULES or (private and module != "__future__"):
                    return False
            case ast.Attribute(attr=attr) if attr.startswith("_"):
                return False
            case ast.Name(id=name) if name in _PY_FORBIDDEN:
                return False
    return True
