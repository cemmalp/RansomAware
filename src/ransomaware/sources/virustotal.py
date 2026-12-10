"""VirusTotal API v3 davranış özeti istemcisi ve rapor dönüştürücü.

Yalnızca **hash ile mevcut davranış özetleri** çekilir; RansomAware VirusTotal'a dosya yüklemez.
Uç nokta: ``GET https://www.virustotal.com/api/v3/files/{sha256}/behaviour_summary``
(başlık ``x-apikey``). Yanıt ``{"data": {...}}`` biçimindedir; rapor yoksa HTTP 404 döner.
Ücretsiz (public) API dakikada 4, günde 500 istekle sınırlıdır.

Etiket sızıntısı önlemi
-----------------------
Özet; sandbox'ların kendi kararlarını da taşır: ``verdicts`` (MALWARE, RANSOM...),
``verdict_labels`` (aile adları, ör. "Akira"), ``verdict_confidence`` ve aile tespit eden
YARA imzaları. Bunlar özellik veya ajan kanıtı olursa model etiketi ezberler. Dönüştürücü bu
alanları atar; ayrıca ``verdict_labels`` ve bilinen aile adlarını içeren imza/kural adlarını
çıkarır. Yalnızca gözlenen davranış (dosya, süreç, komut, kayıt defteri, ağ, CAPA/Sigma ve
davranış imzaları) aktarılır.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from pathlib import PureWindowsPath
from typing import Any
from urllib.parse import quote

from ransomaware.domain import DynamicReport
from ransomaware.dynamic.reports import (
    NOTE_NAME_RE,
    RECOVERY_NEEDLES,
    redact_sample_names,
    with_findings,
)
from ransomaware.log import get_logger
from ransomaware.sources.http import (
    SourceAPIError,
    Transport,
    build_request,
    parse_json,
    urlopen_transport,
)

log = get_logger(__name__)

DEFAULT_BASE_URL = "https://www.virustotal.com/api/v3/"
# Ücretsiz API: dakikada 4 istek → istekler arası güvenli bekleme.
PUBLIC_API_DELAY_S = 15.5

_VERDICT_FIELDS = ("verdicts", "verdict_labels", "verdict_confidence")
_FAMILY_SIG_FORMATS = {"SIG_FORMAT_YARA"}
_SAMPLEPATH_RE = re.compile(r"%SAMPLEPATH%\\([^\"\\]+?)(?:\"|\s|$)", re.I)


class VirusTotalClient:
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        transport: Transport = urlopen_transport,
        timeout_s: float = 30.0,
    ) -> None:
        if not api_key:
            raise ValueError("VirusTotal API anahtarı gerekli (VIRUSTOTAL_API_KEY).")
        self._key = api_key
        self._base = base_url.rstrip("/") + "/"
        self._transport = transport
        self._timeout = timeout_s

    def behaviour_summary(self, sha256: str) -> dict[str, Any] | None:
        """Davranış özetini döndürür; VirusTotal'da rapor yoksa ``None``."""
        url = f"{self._base}files/{quote(sha256)}/behaviour_summary"
        req = build_request(url, headers={"x-apikey": self._key})
        try:
            body = self._transport(req, self._timeout)
        except SourceAPIError as exc:
            if str(exc).startswith("HTTP 404"):
                return None
            raise
        payload = parse_json(body, "VirusTotal behaviour_summary")
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, dict) or not _has_behaviour(data):
            return None
        return data


def _has_behaviour(data: Mapping[str, Any]) -> bool:
    return any(v for k, v in data.items() if k not in _VERDICT_FIELDS)


# --------------------------------------------------------------------------- dönüştürücü


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _strs(value: Any) -> list[str]:
    return [v for v in _list(value) if isinstance(v, str) and v]


def _mentions(text: str, needles: Iterable[str]) -> bool:
    low = text.lower()
    return any(n in low for n in needles)


def _signature_names(data: Mapping[str, Any], family_terms: set[str]) -> tuple[list[str], int]:
    names: set[str] = set()
    redacted = 0
    for s in _list(data.get("signature_matches")):
        if not isinstance(s, dict):
            continue
        name = s.get("name") or s.get("description")
        if not isinstance(name, str) or not name:
            continue
        texts = [str(s.get(k) or "") for k in ("name", "description", "id", "rule_src")]
        if s.get("format") in _FAMILY_SIG_FORMATS or any(_mentions(t, family_terms) for t in texts):
            redacted += 1
            continue
        names.add(name)
    for r in _list(data.get("sigma_analysis_results")):
        title = r.get("rule_title") if isinstance(r, dict) else None
        if isinstance(title, str) and title:
            if _mentions(title, family_terms):
                redacted += 1
            else:
                names.add(f"sigma: {title}")
    return sorted(names), redacted


def _process_name(entry: str) -> str | None:
    text = entry.strip()
    exe = text[1:].split('"', 1)[0] if text.startswith('"') else text.split(" ", 1)[0]
    name = PureWindowsPath(exe).name.lower()
    return name or None


def _hosts(data: Mapping[str, Any]) -> set[str]:
    hosts: set[str] = set()
    for d in _list(data.get("dns_lookups")):
        if isinstance(d, dict) and isinstance(d.get("hostname"), str):
            hosts.add(d["hostname"])
    for t in _list(data.get("ip_traffic")):
        if isinstance(t, dict) and isinstance(t.get("destination_ip"), str):
            hosts.add(t["destination_ip"])
    return hosts


def parse_virustotal(
    data: Mapping[str, Any],
    *,
    sha256: str,
    source: str,
    family_names: Iterable[str] = (),
) -> DynamicReport:
    """VirusTotal davranış özetini aile kararları ayıklanmış ``DynamicReport``'a çevirir.

    ``family_names`` (ör. labels.csv'deki aileler) ve rapordaki ``verdict_labels`` adlarını
    içeren imza/kural adları atılır.
    """
    family_terms = {
        f.lower()
        for f in (*family_names, *_strs(data.get("verdict_labels")))
        if isinstance(f, str) and len(f) >= 3
    }

    written = _strs(data.get("files_written"))
    deleted = _strs(data.get("files_deleted"))
    commands = list(dict.fromkeys(_strs(data.get("command_executions"))))
    processes = {
        n
        for n in (
            *(_process_name(p) for p in _strs(data.get("processes_created"))),
            *(
                _process_name(p["name"])
                for p in _list(data.get("processes_tree"))
                if isinstance(p, dict) and isinstance(p.get("name"), str)
            ),
        )
        if n
    }
    signatures, redacted = _signature_names(data, family_terms)
    if redacted:
        log.debug("%d aile atama imzası sızıntı önlemi için çıkarıldı", redacted)

    # Örneğin gönderildiği ad (%SAMPLEPATH%\akira.exe) davranış değildir → gizlenir.
    sample_names = {m for c in commands for m in _SAMPLEPATH_RE.findall(c)} | {sha256}
    recovery_raw = [c for c in commands if any(n in c.lower() for n in RECOVERY_NEEDLES)]
    commands = redact_sample_names(commands, sample_names)
    processes = set(redact_sample_names(sorted(processes), sample_names))

    extensions = {PureWindowsPath(p).suffix.lower() for p in written if PureWindowsPath(p).suffix}
    notes = [p for p in written if NOTE_NAME_RE.search(PureWindowsPath(p).name)]
    recovery = redact_sample_names(recovery_raw, sample_names)

    report = DynamicReport(
        sha256=sha256,
        source=source,
        files_written=len(written),
        files_deleted=len(deleted),
        distinct_extensions_written=len(extensions),
        ransom_note_drops=len(notes),
        recovery_inhibition_commands=len(recovery),
        processes=sorted(processes),
        commands=commands[:50],
        registry_writes=len(_list(data.get("registry_keys_set"))),
        network_hosts=sorted(_hosts(data))[:50],
        signatures=signatures,
    )
    return with_findings(report, notes=notes, recovery_cmds=recovery)
