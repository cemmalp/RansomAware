"""Açıkça zararsız komut dosyalarını tanıma.

Tehlikeli komut aramak yetmez; saldırgan komutu gizleyebilir. Bu yüzden burada tersi yapılır:
yalnızca **her satırı** kısa bir izin listesine uyan dosya zararsız sayılır. Tanınmayan tek bir
satır bile varsa sonuç ``False`` olur ve dosya "belirsiz" kalır.
"""

from __future__ import annotations

import ast
import re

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
