"""Sandbox davranış raporları.

RansomAware dosyaları kendisi çalıştırmaz. Dinamik bulgular, izole sandbox
ortamlarında (ör. CAPE) üretilmiş raporlardan okunur. Rapor deposu
``<reports_dir>/<sha256>.json`` dosyalarını arar; dosya ya CAPE raporu ya da
``DynamicReport`` şemasında normalize edilmiş JSON olabilir.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from pathlib import Path, PureWindowsPath
from typing import Any, Protocol

from ransomaware.domain import DynamicReport, Finding, Severity
from ransomaware.log import get_logger
from ransomaware.static.indicators import CATEGORY_BY_KEY

log = get_logger(__name__)

NOTE_NAME_RE = re.compile(r"(readme|read_me|restore|decrypt|how[_-]?to|recover|akira_readme)", re.I)
RECOVERY_NEEDLES = CATEGORY_BY_KEY["recovery_inhibition"].strings
SAMPLE_PLACEHOLDER = "<sample>"


def redact_sample_names(texts: Iterable[str], names: Iterable[str]) -> list[str]:
    """Örneğin kendi dosya adını (gönderenin verdiği ad, ör. ``akira.exe``) gizler.

    Dosya adı davranış değil meta veridir; aileyi doğrudan ele verebilir. Uzantılı ve uzantısız
    hâli, büyük/küçük harf duyarsız olarak ``<sample>`` ile değiştirilir.
    """
    variants: set[str] = set()
    for n in names:
        base = PureWindowsPath(n.strip().strip('"')).name
        if len(base) < 3:
            continue
        variants.add(base)
        stem = PureWindowsPath(base).stem
        if len(stem) >= 4:
            variants.add(stem)
    if not variants:
        return list(texts)
    # Kelime sınırı: "akira" → gizlenir, "akira_readme.txt" (fidye notu = davranış) korunur.
    alternatives = "|".join(re.escape(v) for v in sorted(variants, key=len, reverse=True))
    pattern = re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)", re.I)
    lowered = [v.lower() for v in variants]
    out: list[str] = []
    for t in texts:
        # Sandbox bazen adı kırpar (ör. önekini atar): adın parçası olan uzun girdiler de gizlenir.
        if len(t) >= 12 and any(t.strip().lower() in v for v in lowered):
            out.append(SAMPLE_PLACEHOLDER)
            continue
        red = pattern.sub(SAMPLE_PLACEHOLDER, t)
        # "<sample>.exe" → "<sample>" (uzantısız eşleşmeden kalan çift uzantıları sadeleştir)
        red = re.sub(
            re.escape(SAMPLE_PLACEHOLDER) + r"(\.[A-Za-z0-9]{1,4})+", SAMPLE_PLACEHOLDER, red
        )
        out.append(red)
    return list(dict.fromkeys(out))


class DynamicReportProvider(Protocol):
    def get(self, sha256: str) -> DynamicReport | None: ...


class LocalReportStore:
    """Yerel dizindeki sandbox raporlarını okur."""

    def __init__(self, reports_dir: Path) -> None:
        self._dir = reports_dir

    def get(self, sha256: str) -> DynamicReport | None:
        path = self._dir / f"{sha256}.json"
        if not path.is_file():
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            log.warning("Geçersiz rapor biçimi: %s", path)
            return None
        if "behavior" in raw:
            return parse_cape_report(raw, sha256=sha256, source=f"cape:{path.name}")
        return DynamicReport.model_validate(raw)


# --------------------------------------------------------------------------- CAPE


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _strs(values: Iterable[Any]) -> list[str]:
    return [v for v in values if isinstance(v, str)]


def parse_cape_report(report: Mapping[str, Any], *, sha256: str, source: str) -> DynamicReport:
    behavior = report.get("behavior") or {}
    summary: Mapping[str, Any] = behavior.get("summary") or {}

    written = _strs(_as_list(summary.get("write_files")))
    deleted = _strs(_as_list(summary.get("delete_files")))
    moved = _as_list(summary.get("move_files"))
    commands = _strs(_as_list(summary.get("executed_commands")))
    reg_writes = _as_list(summary.get("write_keys"))
    processes = sorted(
        {
            p.get("process_name", "")
            for p in _as_list(behavior.get("processes"))
            if isinstance(p, dict) and p.get("process_name")
        }
    )

    hosts: set[str] = set()
    for h in _as_list((report.get("network") or {}).get("hosts")):
        if isinstance(h, str):
            hosts.add(h)
        elif isinstance(h, dict) and isinstance(h.get("ip"), str):
            hosts.add(h["ip"])

    signatures = sorted(
        {
            s["name"]
            for s in _as_list(report.get("signatures"))
            if isinstance(s, dict) and s.get("name")
        }
    )

    extensions = {PureWindowsPath(p).suffix.lower() for p in written if PureWindowsPath(p).suffix}
    notes = [p for p in written if NOTE_NAME_RE.search(PureWindowsPath(p).name)]
    recovery_cmds = [c for c in commands if any(n in c.lower() for n in RECOVERY_NEEDLES)]

    return with_findings(
        DynamicReport(
            sha256=sha256,
            source=source,
            files_written=len(written),
            files_renamed=len(moved),
            files_deleted=len(deleted),
            distinct_extensions_written=len(extensions),
            ransom_note_drops=len(notes),
            recovery_inhibition_commands=len(recovery_cmds),
            processes=processes,
            commands=commands[:50],
            registry_writes=len(reg_writes),
            network_hosts=sorted(hosts)[:50],
            signatures=signatures,
        ),
        notes=notes,
        recovery_cmds=recovery_cmds,
    )


# Toplu dosya değişikliği eşikleri (tek bir sandbox çalıştırması için)
_MASS_RENAME = 50
_MASS_WRITE = 200


def with_findings(
    report: DynamicReport, *, notes: list[str], recovery_cmds: list[str]
) -> DynamicReport:
    findings: list[Finding] = []
    if report.files_renamed >= _MASS_RENAME or report.files_written >= _MASS_WRITE:
        findings.append(
            Finding(
                id="D-mass_file_modification",
                source="dynamic",
                category="mass_file_modification",
                severity=Severity.HIGH,
                description="Kısa sürede çok sayıda dosya yazıldı/yeniden adlandırıldı",
                evidence=[
                    f"yazılan={report.files_written}",
                    f"yeniden adlandırılan={report.files_renamed}",
                    f"silinen={report.files_deleted}",
                ],
            )
        )
    if notes:
        findings.append(
            Finding(
                id="D-ransom_note_drop",
                source="dynamic",
                category="ransom_note",
                severity=Severity.HIGH,
                description="Fidye notu olabilecek dosyalar bırakıldı",
                evidence=notes[:10],
            )
        )
    if recovery_cmds:
        findings.append(
            Finding(
                id="D-recovery_inhibition",
                source="dynamic",
                category="recovery_inhibition",
                severity=Severity.HIGH,
                description="Gölge kopya/yedek silme veya kurtarmayı engelleme komutu çalıştırıldı",
                evidence=recovery_cmds[:10],
            )
        )
    if report.signatures:
        findings.append(
            Finding(
                id="D-sandbox_signatures",
                source="dynamic",
                category="sandbox_signature",
                severity=Severity.MEDIUM,
                description="Sandbox davranış imzaları tetiklendi",
                evidence=report.signatures[:20],
            )
        )
    return report.model_copy(update={"findings": findings})
