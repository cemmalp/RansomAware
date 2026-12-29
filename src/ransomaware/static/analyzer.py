"""Statik analiz: dosya çalıştırılmadan PE yapısı, import'lar, entropi ve dizgiler incelenir."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

import pefile

from ransomaware.domain import Finding, FormatCategory, SectionInfo, Severity, StaticReport
from ransomaware.log import get_logger
from ransomaware.static.formats import inspect_format, name_findings
from ransomaware.static.indicators import CATEGORIES, CATEGORY_BY_KEY, PACKED_SECTION_ENTROPY

log = get_logger(__name__)

_ASCII_RE = re.compile(rb"[\x20-\x7e]{5,}")
_UTF16_RE = re.compile(rb"(?:[\x20-\x7e]\x00){5,}")
_MAX_STRINGS = 50_000
_TOPIC_WORDS = re.compile(r"ransoma?ware|readme\.txt")
_MAX_MATCHES_PER_CATEGORY = 20

_IMAGE_SCN_MEM_EXECUTE = 0x20000000
_IMAGE_SCN_MEM_WRITE = 0x80000000
_IMAGE_DIRECTORY_ENTRY_SECURITY = 4


def shannon_entropy(data: bytes) -> float:
    if not data:
        return 0.0
    counts = Counter(data)
    total = len(data)
    return -sum((c / total) * math.log2(c / total) for c in counts.values())


def extract_strings(data: bytes, limit: int = _MAX_STRINGS) -> list[str]:
    out: list[str] = []
    for m in _ASCII_RE.finditer(data):
        out.append(m.group().decode("ascii"))
        if len(out) >= limit:
            return out
    for m in _UTF16_RE.finditer(data):
        out.append(m.group().decode("utf-16-le"))
        if len(out) >= limit:
            break
    return out


def _optional_tlsh(data: bytes) -> str | None:
    try:
        import tlsh
    except ImportError:
        return None
    value = tlsh.hash(data)
    return None if not value or value == "TNULL" else str(value)


def _section_name(raw: bytes) -> str:
    return raw.rstrip(b"\x00").decode("latin-1", errors="replace")


class StaticAnalyzer:
    """Bir dosyayı okuyup ``StaticReport`` üretir. Dosya asla çalıştırılmaz."""

    def analyze(self, path: Path, sha256: str, name: str | None = None) -> StaticReport:
        """``name``: kullanıcının gördüğü dosya adı; karantinadaki ad uzantısızdır."""
        return self.analyze_bytes(path.read_bytes(), sha256, name)

    def analyze_bytes(self, data: bytes, sha256: str, name: str | None = None) -> StaticReport:
        strings = extract_strings(data)
        base: dict[str, object] = {
            "sha256": sha256,
            "size": len(data),
            "entropy": round(shannon_entropy(data), 4),
            "tlsh": _optional_tlsh(data),
        }

        try:
            pe = pefile.PE(data=data, fast_load=False)
        except pefile.PEFormatError as exc:
            counts, matches = _match_indicators(imports=[], strings=strings)
            file_format, format_findings = inspect_format(data, name)
            findings = _build_findings(counts, matches, sections=[], has_signature=False)
            if _only_mentions_ransomware(strings):
                findings = [f for f in findings if f.category != "ransom_note"]
            if file_format.category in {FormatCategory.PASSIVE, FormatCategory.DOCUMENT}:
                # Bu türlerde göstergeler yalnızca metin olarak geçer, komut olarak çalışmaz.
                findings = [f.model_copy(update={"severity": Severity.INFO}) for f in findings]
            return StaticReport.model_validate(
                {
                    **base,
                    "is_pe": False,
                    "file_format": file_format,
                    "parse_error": str(exc),
                    "indicator_counts": counts,
                    "indicator_matches": matches,
                    "findings": format_findings + findings,
                }
            )

        try:
            sections = [
                SectionInfo(
                    name=_section_name(s.Name),
                    entropy=round(s.get_entropy(), 4),
                    raw_size=int(s.SizeOfRawData),
                    virtual_size=int(s.Misc_VirtualSize),
                    executable=bool(s.Characteristics & _IMAGE_SCN_MEM_EXECUTE),
                    writable=bool(s.Characteristics & _IMAGE_SCN_MEM_WRITE),
                )
                for s in pe.sections
            ]
            imports = list(_iter_imports(pe))
            sec_dir = pe.OPTIONAL_HEADER.DATA_DIRECTORY[_IMAGE_DIRECTORY_ENTRY_SECURITY]
            has_signature = bool(sec_dir.VirtualAddress and sec_dir.Size)
            overlay_offset = pe.get_overlay_data_start_offset()
            counts, matches = _match_indicators(imports=imports, strings=strings)
            findings = name_findings(name, is_pe=True)
            findings += _build_findings(counts, matches, sections, has_signature)

            return StaticReport.model_validate(
                {
                    **base,
                    "is_pe": True,
                    "is_dll": pe.is_dll(),
                    "is_64bit": pe.OPTIONAL_HEADER.Magic == 0x20B,
                    "compile_timestamp": int(pe.FILE_HEADER.TimeDateStamp),
                    "sections": sections,
                    "imports": imports,
                    "imphash": pe.get_imphash() or None,
                    "has_signature": has_signature,
                    "has_overlay": overlay_offset is not None,
                    "indicator_counts": counts,
                    "indicator_matches": matches,
                    "findings": findings,
                }
            )
        finally:
            pe.close()


# --------------------------------------------------------------------------- yardımcılar


def _iter_imports(pe: pefile.PE) -> Iterable[str]:
    for entry in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []):
        dll = entry.dll.decode("latin-1", errors="replace").lower()
        for imp in entry.imports:
            if imp.name:
                yield f"{dll}!{imp.name.decode('latin-1', errors='replace')}"
            else:
                yield f"{dll}!ord{imp.ordinal}"


def _match_indicators(
    *, imports: list[str], strings: list[str]
) -> tuple[dict[str, int], dict[str, list[str]]]:
    import_names = {i.split("!", 1)[-1] for i in imports}
    lowered = [s.lower() for s in strings]
    counts: dict[str, int] = {}
    matches: dict[str, list[str]] = {}

    for cat in CATEGORIES:
        hits: list[str] = sorted(cat.apis & import_names)
        # Import tablosunda olmayıp dinamik olarak çözülen API adları dizgilerde görünebilir.
        hits += sorted({s for s in strings if s in cat.apis} - set(hits))
        for needle in sorted(cat.strings):
            hits += [strings[i] for i, s in enumerate(lowered) if needle in s][:5]
        unique = list(dict.fromkeys(hits))
        counts[cat.key] = len(unique)
        if unique:
            matches[cat.key] = unique[:_MAX_MATCHES_PER_CATEGORY]
    return counts, matches


def _only_mentions_ransomware(strings: list[str]) -> bool:
    """Metinde yalnızca konu adı ("ransomware") veya README.txt geçiyor; bunlar fidye notu değildir.

    Windows programlarında kullanılmaz: model bu göstergenin ham sayısıyla eğitildi.
    """
    needles = CATEGORY_BY_KEY["ransom_note"].strings
    rest = (_TOPIC_WORDS.sub(" ", s.lower()) for s in strings)
    return not any(n in s for s in rest for n in needles)


def _build_findings(
    counts: dict[str, int],
    matches: dict[str, list[str]],
    sections: list[SectionInfo],
    has_signature: bool,
) -> list[Finding]:
    findings: list[Finding] = []
    for cat in CATEGORIES:
        if counts.get(cat.key):
            findings.append(
                Finding(
                    id=f"S-{cat.key}",
                    source="static",
                    category=cat.key,
                    severity=cat.severity,
                    description=cat.description,
                    evidence=matches.get(cat.key, [])[:10],
                )
            )

    packed = [s for s in sections if s.entropy >= PACKED_SECTION_ENTROPY and s.raw_size > 0]
    if packed:
        findings.append(
            Finding(
                id="S-high_entropy_section",
                source="static",
                category="packing",
                severity=Severity.MEDIUM,
                description="Yüksek entropili bölüm: paketlenmiş veya şifrelenmiş içerik olabilir",
                evidence=[f"{s.name} (entropi {s.entropy})" for s in packed],
            )
        )
    wx = [s for s in sections if s.executable and s.writable]
    if wx:
        findings.append(
            Finding(
                id="S-writable_executable_section",
                source="static",
                category="packing",
                severity=Severity.LOW,
                description="Hem yazılabilir hem çalıştırılabilir bölüm",
                evidence=[s.name for s in wx],
            )
        )
    if sections and not has_signature:
        findings.append(
            Finding(
                id="S-unsigned",
                source="static",
                category="signature",
                severity=Severity.INFO,
                description="Dosyada dijital imza bulunmuyor",
            )
        )
    return findings
