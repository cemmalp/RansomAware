"""Etkin içerik taşıyabilen belgelerin (PDF, Office, RTF, web) denetimi."""

from __future__ import annotations

import re
import zipfile
import zlib

from ransomaware.domain import FileFormat, Finding, FormatCategory, Severity
from ransomaware.static.common import MACRO_EXT, contains_pe, extension, make_finding, make_format

# Sıkıştırılmış içerik açılırken toplam bellek sınırı (zip/zlib bombalarına karşı)
_MAX_INFLATED = 64 * 1024 * 1024

WEB_PAGE = "Web sayfası"


def inspect_web(text: str) -> tuple[FileFormat, list[Finding]]:
    active = re.search(
        r"<script|javascript:|vbscript:|<iframe|<object|<embed|<form|http-equiv|\son\w+\s*=",
        text,
        re.I,
    )
    if not active:
        return make_format(WEB_PAGE, FormatCategory.DOCUMENT), []
    return (
        make_format(WEB_PAGE, FormatCategory.DOCUMENT, inspected=False),
        [
            make_finding(
                "web_active_content", Severity.LOW, "Sayfa açıldığında çalışan kod içeriyor"
            )
        ],
    )


def inspect_rtf(data: bytes) -> tuple[FileFormat, list[Finding]]:
    findings = []
    if re.search(rb"\\obj(?:data|update|ocx|autlink)", data):
        findings.append(
            make_finding(
                "embedded_object", Severity.MEDIUM, "Belgeye gömülü çalıştırılabilir nesne var"
            )
        )
    return make_format("RTF belgesi", FormatCategory.DOCUMENT), findings


def inspect_ole(data: bytes) -> tuple[FileFormat, list[Finding]]:
    """Eski Office (.doc/.xls/.ppt) ve MSI. Tam ayrıştırılmadığı için "güvenli" denmez."""
    findings = []
    if "_VBA_PROJECT".encode("utf-16-le") in data:
        findings.append(_macro_finding())
    fmt = make_format(
        "Eski biçimli Office veya kurulum dosyası", FormatCategory.DOCUMENT, inspected=False
    )
    return fmt, findings


def inspect_pdf(data: bytes) -> tuple[FileFormat, list[Finding]]:
    outside, streams, complete = _split_pdf(data)
    # PDF adları "/J#61vaScript" gibi kaçışlarla gizlenebilir.
    body = re.sub(rb"#([0-9a-fA-F]{2})", lambda m: bytes([int(m[1], 16)]), outside)

    def has(*names: bytes) -> bool:
        return any(re.search(rb"/" + n + rb"(?![A-Za-z0-9])", body) for n in names)

    findings = []
    if has(b"JavaScript", b"JS"):
        findings.append(
            make_finding(
                "pdf_javascript", Severity.MEDIUM, "PDF açıldığında çalışabilen kod içeriyor"
            )
        )
    if has(b"Launch"):
        findings.append(
            make_finding("pdf_launch", Severity.HIGH, "PDF başka bir program başlatmaya çalışıyor")
        )
    if has(b"EmbeddedFile", b"EmbeddedFiles"):
        findings.append(
            make_finding("pdf_attachment", Severity.MEDIUM, "PDF içine başka dosya gömülü")
        )
    if any(contains_pe(s) for s in streams):
        findings.append(
            make_finding(
                "embedded_program",
                Severity.HIGH,
                "Dosyanın içine gizlenmiş bir Windows programı var",
            )
        )
    inspected = complete and not has(b"Encrypt")
    return make_format("PDF belgesi", FormatCategory.DOCUMENT, inspected=inspected), findings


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


def inspect_ooxml(
    zf: zipfile.ZipFile, infos: list[zipfile.ZipInfo]
) -> tuple[FileFormat, list[Finding]]:
    findings: list[Finding] = []
    inspected = not any(i.flag_bits & 0x1 for i in infos)
    names = [i.filename.lower() for i in infos]

    if any(
        n.endswith("vbaproject.bin") or "/macrosheets/" in n or extension(n) in MACRO_EXT
        for n in names
    ):
        findings.append(_macro_finding())
    if any("/activex/" in n for n in names):
        findings.append(
            make_finding("office_activex", Severity.MEDIUM, "Belgede ActiveX denetimi var")
        )
    if any("/embeddings/" in n and n.endswith(".bin") for n in names):
        # Matematik denklemleri de böyle saklanır; tek başına tehlike işareti değildir.
        findings.append(make_finding("embedded_object", Severity.LOW, "Belgede gömülü nesne var"))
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
                # "<" dışlanır: kapanmayan etiket tekrarları aramayı karesel uzatmasın.
                for tag in re.findall(rb"<Relationship\b[^<>]*>", content, re.I)
            )
        else:
            dde = dde or bool(
                re.search(rb"<(?:w:)?instrText[^<>]*>\s*DDE(?:AUTO)?\b|<(?:x:)?ddeLink\b", content)
            )
    if remote:
        findings.append(
            make_finding(
                "remote_template", Severity.HIGH, "Belge açılırken internetten içerik yüklüyor"
            )
        )
    if dde:
        findings.append(
            make_finding(
                "office_dde", Severity.HIGH, "Belge açılırken başka program çalıştırabiliyor"
            )
        )
    return make_format("Office belgesi", FormatCategory.DOCUMENT, inspected=inspected), findings


def _macro_finding() -> Finding:
    return make_finding(
        "office_macro", Severity.MEDIUM, "Belge makro (çalıştırılabilir kod) içeriyor"
    )
