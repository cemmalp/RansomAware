"""MalwareBazaar ve Triage istemcileri; ağ yerine sahte transport kullanılır."""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import pytest
from typer.testing import CliRunner

from ransomaware.cli import app
from ransomaware.features import STATIC_FEATURES
from ransomaware.sources import (
    MalwareBazaarClient,
    SourceAPIError,
    TriageClient,
    VirusTotalClient,
    parse_triage,
    parse_virustotal,
    to_label_rows,
)
from ransomaware.sources.triage import behavioral_task_ids

SHA_A = "a" * 64
SHA_B = "b" * 64


class FakeTransport:
    def __init__(self, routes: dict[str, bytes]) -> None:
        self.routes = routes
        self.requests: list[urllib.request.Request] = []

    def __call__(self, req: urllib.request.Request, timeout: float) -> bytes:
        self.requests.append(req)
        for fragment, body in self.routes.items():
            if fragment in req.full_url:
                return body
        raise SourceAPIError(f"HTTP 404: {req.full_url}", status=404)


def _mb(payload: dict[str, Any]) -> FakeTransport:
    return FakeTransport({"mb-api.abuse.ch": json.dumps(payload).encode()})


# --------------------------------------------------------------------------- MalwareBazaar


def test_mb_by_signature_and_labels() -> None:
    transport = _mb(
        {
            "query_status": "ok",
            "data": [
                {
                    "sha256_hash": SHA_A,
                    "first_seen": "2023-05-10 12:00:00",
                    "file_type": "exe",
                    "signature": "Akira",
                    "tags": ["akira", "ransomware"],
                },
                {"sha256_hash": SHA_B, "first_seen": None, "file_type": "elf", "tags": None},
            ],
        }
    )
    client = MalwareBazaarClient("key", transport=transport)
    samples = client.by_signature("Akira", limit=5000)

    req = transport.requests[0]
    assert req.get_method() == "POST"
    assert req.get_header("Auth-key") == "key"
    form = parse_qs((req.data or b"").decode())
    assert form == {"query": ["get_siginfo"], "signature": ["Akira"], "limit": ["1000"]}

    rows = to_label_rows(samples, family="Akira")
    assert [(r.sha256, r.family, r.label, str(r.first_seen)) for r in rows] == [
        (SHA_A, "akira", 1, "2023-05-10")
    ]


def test_mb_no_results_and_errors() -> None:
    assert MalwareBazaarClient("k", transport=_mb({"query_status": "no_results"})).by_tag("x") == []
    with pytest.raises(SourceAPIError, match="no_api_key"):
        MalwareBazaarClient("k", transport=_mb({"query_status": "no_api_key"})).by_tag("x")


def test_mb_download_keeps_zip_closed(tmp_path: Path) -> None:
    ok = FakeTransport({"mb-api.abuse.ch": b"PK\x03\x04encrypted"})
    out = MalwareBazaarClient("k", transport=ok).download_zip(SHA_A, tmp_path)
    assert out.name == f"{SHA_A}.zip"
    assert out.read_bytes().startswith(b"PK")

    bad = _mb({"query_status": "file_not_found"})
    with pytest.raises(SourceAPIError, match="file_not_found"):
        MalwareBazaarClient("k", transport=bad).download_zip(SHA_A, tmp_path)


# --------------------------------------------------------------------------- Triage

OVERVIEW = {
    "analysis": {"score": 10, "family": ["akira"], "tags": ["family:akira", "ransomware"]},
    "tasks": {"230510-abc-behavioral1": {}, "230510-abc-static1": {}},
    "signatures": [
        {"name": "Akira ransomware", "score": 10, "tags": ["family:akira"]},
        {"name": "Deletes shadow copies", "score": 9, "tags": ["ransomware"]},
        {"name": "Rule to detect Lockbit 3.0 ransomware Windows payload", "tags": []},
        {"name": "Akira note strings", "tags": []},
    ],
    "extracted": [{"ransom_note": {"family": "akira", "note": "Hi friends..."}}],
    "sample": {"target": "Akira.exe"},
}
TASK_REPORT = {
    "processes": [
        {"image": "C:\\Users\\a\\Akira.exe", "cmd": "akira.exe -p C:\\ --note akira_readme.txt"},
        {
            "image": "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe",
            "cmd": ["powershell", "Get-WmiObject Win32_Shadowcopy | Remove-WmiObject"],
        },
    ],
    "signatures": [{"name": "Modifies extensions of user files", "tags": []}],
    "network": {"flows": [{"dst": "10.1.2.3:445", "domain": ""}, {"dst": "[::1]:80"}]},
}


def _triage() -> FakeTransport:
    return FakeTransport(
        {
            "search?query=sha256%3A": json.dumps(
                {"data": [{"id": "230510-abc", "status": "reported"}]}
            ).encode(),
            "overview.json": json.dumps(OVERVIEW).encode(),
            "behavioral1/report_triage.json": json.dumps(TASK_REPORT).encode(),
        }
    )


def test_triage_fetch_flow() -> None:
    transport = _triage()
    result = TriageClient("key", transport=transport).fetch(SHA_A)

    assert result is not None
    overview, tasks = result
    assert overview["analysis"]["score"] == 10
    assert len(tasks) == 1
    assert transport.requests[0].get_header("Authorization") == "Bearer key"
    assert all(r.full_url.startswith("https://tria.ge/api/v0/") for r in transport.requests)


def test_triage_not_found() -> None:
    transport = FakeTransport({"search": json.dumps({"data": []}).encode()})
    assert TriageClient("k", transport=transport).fetch(SHA_A) is None


def test_task_ids_accept_both_shapes() -> None:
    assert behavioral_task_ids({"tasks": {"x-behavioral1": {}, "x-static1": {}}}) == ["behavioral1"]
    assert behavioral_task_ids({"tasks": [{"name": "behavioral2"}]}) == ["behavioral2"]


def test_parse_triage_redacts_family_verdicts() -> None:
    report = parse_triage(OVERVIEW, [TASK_REPORT], sha256=SHA_A, source="triage:test")

    assert "Akira ransomware" not in report.signatures  # aile ataması → sızıntı
    assert report.signatures == ["Deletes shadow copies", "Modifies extensions of user files"]
    # Yalnızca gözlenen fidye notu adı (davranış) kalır; dosya adı ve aile kararları gizli.
    assert "akira" not in report.model_dump_json().lower().replace("akira_readme", "")
    assert report.processes == ["<sample>", "powershell.exe"]
    assert report.commands[0] == "<sample> -p C:\\ --note akira_readme.txt"
    assert report.recovery_inhibition_commands == 1
    assert report.ransom_note_drops == 1
    assert report.network_hosts == ["10.1.2.3", "[::1]:80"]
    ids = {f.id for f in report.findings}
    assert {"D-recovery_inhibition", "D-ransom_note_drop", "D-sandbox_signatures"} <= ids


# --------------------------------------------------------------------------- sızıntı koruması


def test_choose_static_features_when_coverage_is_imbalanced() -> None:
    from ransomaware.features import FEATURE_NAMES
    from ransomaware.ml.dataset import DatasetRecord
    from ransomaware.ml.training import choose_feature_names

    def rec(i: int, label: int, dyn: bool) -> DatasetRecord:
        feats = dict.fromkeys(FEATURE_NAMES, 0.0)
        feats["has_dynamic"] = float(dyn)
        return DatasetRecord(
            sha256=f"{i:064x}",
            family="x",
            label=label,
            first_seen=None,
            imphash=None,
            tlsh=None,
            features=feats,
        )

    imbalanced = [rec(i, 1, True) for i in range(10)] + [rec(i + 10, 0, False) for i in range(10)]
    names, reason = choose_feature_names(imbalanced)
    assert names == STATIC_FEATURES
    assert "dengesiz" in reason

    balanced = [rec(i, i % 2, True) for i in range(20)]
    assert choose_feature_names(balanced)[0] == FEATURE_NAMES


# --------------------------------------------------------------------------- CLI güvenlik kapısı


def test_mb_download_requires_isolation_flag() -> None:
    result = CliRunner().invoke(app, ["sources", "mb-download"])
    assert result.exit_code == 2
    assert "izole" in result.output


# --------------------------------------------------------------------------- etiket doğrulama

VI_AKIRA = {
    "ANY.RUN": [{"malware_family": None, "tags": ["akira"]}],
    "Intezer": {"verdict": "malicious", "family_name": "Akira Ransomware"},
    "Triage": {"malware_family": "akira", "score": "10"},
    "ReversingLabs": {"threat_name": "Win64.Ransomware.Akira"},
    "UnpacMe": {"detections": ["ContiRansomware"]},
}
VI_FAKE_LOCKBIT = {
    "VMRay": {"malware_family": "EducationalLocker"},
    "Intezer": {"family_name": "Conti"},
    "ReversingLabs": {"threat_name": "Win64.Trojan.AdvML"},
    "ANY.RUN": {"malware_family": "lockbit"},
}


def test_family_normalization() -> None:
    from ransomaware.sources.vendor_labels import family_matches, normalize_family

    assert normalize_family("Akira Ransomware") == "akira"
    assert normalize_family("win_akira_auto") == "akira"
    assert normalize_family("Winnti") == "winnti"
    assert normalize_family("LockBit 3.0") == "lockbit30"
    assert family_matches("lockbit", "LockBit 3.0")
    assert family_matches("lockbit", "LockBitBlack")
    assert not family_matches("akira", "Conti")


def test_check_label_statuses() -> None:
    from ransomaware.sources.vendor_labels import LabelStatus, check_label, vendor_families

    assert vendor_families(VI_FAKE_LOCKBIT) == {
        "ANY.RUN": "lockbit",
        "Intezer": "Conti",
        "VMRay": "EducationalLocker",
    }
    ok = check_label(SHA_A, "akira", VI_AKIRA)
    assert ok.status is LabelStatus.verified
    assert ok.agree == ["Intezer", "ReversingLabs", "Triage"]

    bad = check_label(SHA_B, "lockbit", VI_FAKE_LOCKBIT)
    assert bad.status is LabelStatus.conflict
    assert bad.disagree == {"Intezer": "Conti", "VMRay": "EducationalLocker"}

    assert check_label(SHA_A, "akira", {}).status is LabelStatus.unverified


def test_verify_labels_cli_apply(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from ransomaware import cli_sources
    from ransomaware.config import Settings
    from ransomaware.ml.dataset import read_labels

    labels = tmp_path / "labels.csv"
    labels.write_text(
        "sha256,family,label,source,first_seen\n"
        f"{SHA_A},akira,1,mb,2025-01-01\n{SHA_B},lockbit,1,mb,\n{'c' * 64},benign,0,b,\n",
        encoding="utf-8",
    )
    settings = Settings(MALWAREBAZAAR_AUTH_KEY="k", raw_reports_dir=tmp_path / "raw")

    def route(req: urllib.request.Request, timeout: float) -> bytes:
        form = parse_qs((req.data or b"").decode())
        vi = VI_AKIRA if form["hash"] == [SHA_A] else VI_FAKE_LOCKBIT
        sha = form["hash"][0]
        item = {"sha256_hash": sha, "vendor_intel": vi}
        return json.dumps({"query_status": "ok", "data": [item]}).encode()

    monkeypatch.setattr(cli_sources, "get_settings", lambda: settings)
    monkeypatch.setattr(
        "ransomaware.sources.MalwareBazaarClient",
        lambda key, **_: MalwareBazaarClient(key, transport=route),
    )
    out = tmp_path / "verification.csv"
    args = ["sources", "verify-labels", "--apply", "--delay", "0"]
    result = CliRunner().invoke(app, [*args, "--labels", str(labels), "--out", str(out)])

    assert result.exit_code == 0, result.output
    assert "akira: verified=1" in result.output
    assert "lockbit: verified=0, conflict=1" in result.output
    assert [r.family for r in read_labels(labels)] == ["akira", "benign"]
    assert (tmp_path / "raw" / "malwarebazaar" / f"{SHA_A}.json").is_file()
    assert "EducationalLocker" in out.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- VirusTotal

VT_SUMMARY: dict[str, Any] = {
    "verdicts": ["MALWARE", "RANSOM"],
    "verdict_labels": ["Akira", "Avaddon"],
    "verdict_confidence": 84,
    "command_executions": [
        '"%SAMPLEPATH%\\w.exe" ',
        'powershell.exe -Command "Get-WmiObject Win32_Shadowcopy | Remove-WmiObject"',
    ],
    "processes_created": ['"C:\\Users\\<USER>\\Desktop\\w.exe"', "powershell.exe -Command x"],
    "processes_tree": [{"name": "C:\\Windows\\System32\\wbem\\WmiPrvSE.exe", "process_id": "1"}],
    "files_written": ["C:\\akira_readme.txt", "C:\\data\\a.docx.arcv", "C:\\b.xlsx.arcv"],
    "files_deleted": ["C:\\data\\a.docx"],
    "registry_keys_set": [{"key": "HKCU\\x", "value": "1"}],
    "dns_lookups": [{"hostname": "www.microsoft.com", "resolved_ips": ["1.2.3.4"]}],
    "ip_traffic": [{"destination_ip": "20.69.140.28", "destination_port": 443}],
    "signature_matches": [
        {"name": "ransomware_file_modifications", "description": "..."},
        {"format": "SIG_FORMAT_YARA", "name": "Malicious content matched by YARA rules"},
        {"name": "Win_Avaddon_Ransom", "description": "Detects a family"},
        {"format": "SIG_FORMAT_CAPA", "name": "encrypt data using AES"},
        {"id": "x"},
    ],
    "sigma_analysis_results": [{"rule_title": "Deletion of Volume Shadow Copies via WMI"}],
}


def _vt() -> FakeTransport:
    return FakeTransport(
        {f"files/{SHA_A}/behaviour_summary": json.dumps({"data": VT_SUMMARY}).encode()}
    )


def test_vt_behaviour_summary_request_and_404() -> None:
    transport = _vt()
    client = VirusTotalClient("key", transport=transport)
    assert client.behaviour_summary(SHA_A) == VT_SUMMARY
    req = transport.requests[0]
    assert req.get_method() == "GET"
    assert req.get_header("X-apikey") == "key"
    assert req.full_url.startswith("https://www.virustotal.com/api/v3/")

    assert client.behaviour_summary(SHA_B) is None  # FakeTransport → HTTP 404
    verdict_only = FakeTransport({"behaviour_summary": b'{"data": {"verdicts": ["MALWARE"]}}'})
    assert VirusTotalClient("k", transport=verdict_only).behaviour_summary(SHA_A) is None


def test_vt_other_errors_propagate() -> None:
    def quota(req: urllib.request.Request, timeout: float) -> bytes:
        raise SourceAPIError("HTTP 429: quota", status=429)

    with pytest.raises(SourceAPIError, match="429"):
        VirusTotalClient("k", transport=quota).behaviour_summary(SHA_A)


def test_parse_virustotal_redacts_verdicts() -> None:
    report = parse_virustotal(VT_SUMMARY, sha256=SHA_A, source="virustotal:t")

    assert report.signatures == [
        "encrypt data using AES",
        "ransomware_file_modifications",
        "sigma: Deletion of Volume Shadow Copies via WMI",
    ]
    dumped = report.model_dump_json().lower()
    for leak in ("avaddon", "verdict", "malicious content matched", "malware"):
        assert leak not in dumped
    assert report.processes == ["<sample>", "powershell.exe", "wmiprvse.exe"]
    assert report.commands[0].strip() == '"%SAMPLEPATH%\\<sample>"'
    assert report.files_written == 3
    assert report.files_deleted == 1
    assert report.distinct_extensions_written == 2
    assert report.ransom_note_drops == 1
    assert report.recovery_inhibition_commands == 1
    assert report.registry_writes == 1
    assert report.network_hosts == ["20.69.140.28", "www.microsoft.com"]
    ids = {f.id for f in report.findings}
    assert {"D-recovery_inhibition", "D-ransom_note_drop", "D-sandbox_signatures"} <= ids


def test_redact_sample_names() -> None:
    from ransomaware.dynamic.reports import redact_sample_names

    names = {"_home_x_2025-06-27_ab12_akira_vidar.exe"}
    texts = [
        '"%SAMPLEPATH%\\_home_x_2025-06-27_ab12_akira_vidar.exe" -p',
        "2025-06-27_ab12_akira_vidar.exe",  # sandbox'ın kırptığı ad
        "C:\\akira_readme.txt",
        "cmd.exe /c vssadmin delete shadows",
    ]
    assert redact_sample_names(texts, names) == [
        '"%SAMPLEPATH%\\<sample>" -p',
        "<sample>",
        "C:\\akira_readme.txt",
        "cmd.exe /c vssadmin delete shadows",
    ]


def test_parse_virustotal_redacts_known_family_names() -> None:
    data = {
        "files_written": ["C:\\x.txt"],
        "signature_matches": [{"name": "LockBit3 note"}, {"name": "drops files"}],
    }
    report = parse_virustotal(data, sha256=SHA_A, source="t", family_names=["lockbit3"])
    assert report.signatures == ["drops files"]


def test_fetch_reports_virustotal_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from ransomaware import cli_sources
    from ransomaware.config import Settings

    labels = tmp_path / "labels.csv"
    labels.write_text(
        "sha256,family,label,source,first_seen\n"
        f"{SHA_A},akira,1,mb,2025-01-01\n{SHA_B},benign,0,benign:x,\n",
        encoding="utf-8",
    )
    settings = Settings(
        VIRUSTOTAL_API_KEY="k",
        reports_dir=tmp_path / "reports",
        raw_reports_dir=tmp_path / "raw",
    )
    transport = _vt()
    monkeypatch.setattr(cli_sources, "get_settings", lambda: settings)
    monkeypatch.setattr(
        "ransomaware.sources.VirusTotalClient",
        lambda key, **_: VirusTotalClient(key, transport=transport),
    )

    args = ["sources", "fetch-reports", "--source", "virustotal", "--delay", "0"]
    result = CliRunner().invoke(app, [*args, "--labels", str(labels)])
    assert result.exit_code == 0, result.output
    assert "bulundu=1 yok=1" in result.output
    saved = json.loads((tmp_path / "reports" / f"{SHA_A}.json").read_text(encoding="utf-8"))
    assert saved["source"] == f"virustotal:{SHA_A[:12]}"
    assert (tmp_path / "raw" / "virustotal" / f"{SHA_A}.json").exists()

    # Ağ kullanmadan ham rapordan yeniden üretim
    (tmp_path / "reports" / f"{SHA_A}.json").unlink()
    re = CliRunner().invoke(
        app, ["sources", "reparse", "--source", "virustotal", "--labels", str(labels)]
    )
    assert "1 rapor yeniden" in re.output
    assert (tmp_path / "reports" / f"{SHA_A}.json").exists()

    # İkinci çalıştırma: rapor var + daha önce bulunamadı → kota harcanmaz.
    n_requests = len(transport.requests)
    again = CliRunner().invoke(app, [*args, "--labels", str(labels)])
    assert "bulundu=0 yok=0 hata=0 atlandı=2" in again.output
    assert len(transport.requests) == n_requests


def test_fetch_reports_stops_on_quota(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from ransomaware import cli_sources
    from ransomaware.config import Settings

    labels = tmp_path / "labels.csv"
    labels.write_text(
        f"sha256,family,label,source,first_seen\n{SHA_A},a,1,m,\n{SHA_B},a,1,m,\n",
        encoding="utf-8",
    )
    calls: list[str] = []

    def quota(req: urllib.request.Request, timeout: float) -> bytes:
        calls.append(req.full_url)
        raise SourceAPIError("HTTP 429: quota", status=429)

    settings = Settings(
        VIRUSTOTAL_API_KEY="k", reports_dir=tmp_path / "r", raw_reports_dir=tmp_path / "raw"
    )
    monkeypatch.setattr(cli_sources, "get_settings", lambda: settings)
    monkeypatch.setattr(
        "ransomaware.sources.VirusTotalClient",
        lambda key, **_: VirusTotalClient(key, transport=quota),
    )
    args = ["sources", "fetch-reports", "--source", "virustotal", "--delay", "0"]
    result = CliRunner().invoke(app, [*args, "--labels", str(labels)])
    assert "Kota doldu" in result.output
    assert len(calls) == 1
