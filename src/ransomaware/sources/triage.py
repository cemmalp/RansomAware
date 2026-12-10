"""Hatching Triage (Recorded Future Sandbox) istemcisi ve rapor dönüştürücü.

Yalnızca **hash ile mevcut raporlar** çekilir; RansomAware Triage'a örnek yüklemez.

Etiket sızıntısı önlemi
-----------------------
Triage'ın aile ataması (``analysis.family``), skoru (``analysis.score``) ve aile adını
taşıyan imzalar (``tags`` içinde ``family:...``) sandbox'ın kendi *kararıdır*. Bunlar
özellik veya ajan kanıtı olarak kullanılırsa model/ajanlar etiketi ezberler ve deney
sonuçları anlamsızlaşır. Bu yüzden dönüştürücü bu alanları bilinçli olarak dışarıda bırakır;
yalnızca davranış kanıtı (süreçler, komut satırları, ağ, davranış imzaları) aktarılır.

API: https://tria.ge/docs/  (``Authorization: Bearer <anahtar>``)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import PureWindowsPath
from typing import Any
from urllib.parse import quote

from ransomaware.domain import DynamicReport
from ransomaware.dynamic.reports import RECOVERY_NEEDLES, redact_sample_names, with_findings
from ransomaware.log import get_logger
from ransomaware.sources.http import (
    SourceAPIError,
    Transport,
    build_request,
    parse_json,
    urlopen_transport,
)

log = get_logger(__name__)

DEFAULT_BASE_URL = "https://tria.ge/api/v0/"


class TriageClient:
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        transport: Transport = urlopen_transport,
        timeout_s: float = 30.0,
    ) -> None:
        if not api_key:
            raise ValueError("Triage API anahtarı gerekli (TRIAGE_API_KEY).")
        self._key = api_key
        self._base = base_url.rstrip("/") + "/"
        self._transport = transport
        self._timeout = timeout_s

    def _get(self, path: str) -> Any:
        req = build_request(self._base + path, headers={"Authorization": f"Bearer {self._key}"})
        return parse_json(self._transport(req, self._timeout), f"Triage {path.split('?')[0]}")

    def find_reported(self, sha256: str) -> list[str]:
        """Bu hash için analizi tamamlanmış (``reported``) örnek kimliklerini döndürür."""
        payload = self._get(f"search?query={quote(f'sha256:{sha256}')}")
        items = payload.get("data") if isinstance(payload, dict) else None
        return [
            str(i["id"])
            for i in items or []
            if isinstance(i, dict) and i.get("id") and i.get("status") == "reported"
        ]

    def overview(self, sample_id: str) -> dict[str, Any]:
        data = self._get(f"samples/{quote(sample_id)}/overview.json")
        if not isinstance(data, dict):
            raise SourceAPIError("overview.json nesne değil")
        return data

    def task_report(self, sample_id: str, task_id: str) -> dict[str, Any] | None:
        try:
            data = self._get(f"samples/{quote(sample_id)}/{quote(task_id)}/report_triage.json")
        except SourceAPIError as exc:
            log.debug("Görev raporu alınamadı (%s/%s): %s", sample_id, task_id, exc)
            return None
        return data if isinstance(data, dict) else None

    def fetch(self, sha256: str) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
        """İlk raporlanmış örneğin overview'unu ve davranış görev raporlarını döndürür."""
        ids = self.find_reported(sha256)
        if not ids:
            return None
        sample_id = ids[0]
        ov = self.overview(sample_id)
        reports = [
            r
            for task_id in behavioral_task_ids(ov)
            if (r := self.task_report(sample_id, task_id)) is not None
        ]
        return ov, reports


# --------------------------------------------------------------------------- dönüştürücü


def behavioral_task_ids(overview: Mapping[str, Any]) -> list[str]:
    """``tasks`` hem nesne (anahtar=görev kimliği) hem dizi olarak gelebilir."""
    tasks = overview.get("tasks")
    raw: list[str] = []
    if isinstance(tasks, dict):
        raw = [str(k) for k in tasks]
    elif isinstance(tasks, list):
        raw = [
            str(t.get("name") or t.get("id") or t.get("task") or "")
            for t in tasks
            if isinstance(t, dict)
        ]
    # Kimlik "behavioral1" veya "<örnek-kimliği>-behavioral1" biçiminde olabilir.
    ids = [r.rsplit("-", 1)[-1] for r in raw if r]
    return list(dict.fromkeys(i for i in ids if i.startswith("behavioral")))


def _is_family_attribution(sig: Mapping[str, Any], family_terms: set[str]) -> bool:
    """Aile ataması: ``family:`` etiketi, YARA aile kuralı veya bilinen aile adı geçen imza."""
    tags = sig.get("tags") or []
    if any(isinstance(t, str) and t.startswith("family:") for t in tags):
        return True
    text = " ".join(str(sig.get(k) or "") for k in ("name", "label", "desc")).lower()
    return text.startswith("rule to detect") or any(t in text for t in family_terms)


def _signature_names(sigs: Iterable[Any], family_terms: set[str]) -> tuple[set[str], int]:
    names: set[str] = set()
    redacted = 0
    for s in sigs:
        if not isinstance(s, dict):
            continue
        if _is_family_attribution(s, family_terms):
            redacted += 1
            continue
        name = s.get("name") or s.get("label")
        if isinstance(name, str) and name:
            names.add(name)
    return names, redacted


def _target_names(doc: Mapping[str, Any]) -> set[str]:
    """overview/görev raporundaki gönderim adları (``sample.target``, ``targets[].target``)."""
    names: set[str] = set()
    sample = doc.get("sample")
    targets = doc.get("targets")
    for t in [sample, *(targets if isinstance(targets, list) else [])]:
        if isinstance(t, dict):
            for key in ("target", "name"):
                if isinstance(t.get(key), str) and t[key]:
                    names.add(t[key])
    return names


def _cmd_text(cmd: Any) -> str | None:
    if isinstance(cmd, str):
        return cmd
    if isinstance(cmd, list):
        return " ".join(str(c) for c in cmd)
    return None


def _host(dst: Any) -> str | None:
    if not isinstance(dst, str) or not dst:
        return None
    return dst.rsplit(":", 1)[0] if dst.count(":") == 1 else dst


def parse_triage(
    overview: Mapping[str, Any],
    task_reports: Iterable[Mapping[str, Any]],
    *,
    sha256: str,
    source: str,
    family_names: Iterable[str] = (),
) -> DynamicReport:
    """``family_names`` ve Triage'ın kendi aile kararlarını içeren imzalar atılır."""
    analysis = overview.get("analysis") or {}
    own_families = analysis.get("family") if isinstance(analysis, dict) else None
    family_terms = {
        f.lower()
        for f in (*family_names, *(own_families if isinstance(own_families, list) else []))
        if isinstance(f, str) and len(f) >= 3
    }
    processes: set[str] = set()
    commands: list[str] = []
    hosts: set[str] = set()
    sig_names, redacted = _signature_names(overview.get("signatures") or [], family_terms)

    for rep in task_reports:
        for p in rep.get("processes") or []:
            if not isinstance(p, dict):
                continue
            image = p.get("image")
            if isinstance(image, str) and image:
                processes.add(PureWindowsPath(image).name)
            cmd = _cmd_text(p.get("cmd"))
            if cmd and cmd not in commands:
                commands.append(cmd)
        names, red = _signature_names(rep.get("signatures") or [], family_terms)
        sig_names |= names
        redacted += red
        for flow in (rep.get("network") or {}).get("flows") or []:
            if isinstance(flow, dict):
                for h in (flow.get("domain"), _host(flow.get("dst"))):
                    if isinstance(h, str) and h:
                        hosts.add(h)

    notes = [
        e for e in overview.get("extracted") or [] if isinstance(e, dict) and e.get("ransom_note")
    ]
    recovery = [c for c in commands if any(n in c.lower() for n in RECOVERY_NEEDLES)]

    # Örneğin gönderildiği dosya adı (ör. "akira.exe") davranış değildir → gizlenir.
    sample_names = {sha256} | _target_names(overview)
    for rep in task_reports:
        sample_names |= _target_names(rep)
    processes = set(redact_sample_names(sorted(processes), sample_names))
    commands = redact_sample_names(commands, sample_names)
    recovery = redact_sample_names(recovery, sample_names)
    if redacted:
        log.debug("%d aile atama imzası sızıntı önlemi için çıkarıldı", redacted)

    report = DynamicReport(
        sha256=sha256,
        source=source,
        ransom_note_drops=len(notes),
        recovery_inhibition_commands=len(recovery),
        processes=sorted(processes),
        commands=commands[:50],
        network_hosts=sorted(hosts)[:50],
        signatures=sorted(sig_names),
    )
    return with_findings(
        report,
        notes=[f"fidye notu çıkarıldı ({len(notes)})"] if notes else [],
        recovery_cmds=recovery,
    )
