from __future__ import annotations

import json
from pathlib import Path

from ransomaware.dynamic import LocalReportStore, parse_cape_report

SHA = "a" * 64

CAPE_REPORT = {
    "behavior": {
        "summary": {
            "write_files": [f"C:\\Users\\u\\Documents\\f{i}.docx.akira" for i in range(250)]
            + ["C:\\Users\\u\\Documents\\akira_readme.txt"],
            "move_files": [{"from": "a", "to": "b"}] * 60,
            "delete_files": [],
            "executed_commands": [
                'powershell.exe -Command "Get-WmiObject Win32_Shadowcopy | Remove-WmiObject"'
            ],
            "write_keys": [],
        },
        "processes": [{"process_name": "sample.exe"}, {"process_name": "powershell.exe"}],
    },
    "network": {"hosts": [{"ip": "10.0.0.5"}, "10.0.0.6"]},
    "signatures": [{"name": "ransomware_file_modifications"}],
}


def test_parse_cape_report_findings() -> None:
    report = parse_cape_report(CAPE_REPORT, sha256=SHA, source="test")

    assert report.files_written == 251
    assert report.files_renamed == 60
    assert report.ransom_note_drops == 1
    assert report.recovery_inhibition_commands == 1
    assert report.network_hosts == ["10.0.0.5", "10.0.0.6"]
    ids = {f.id for f in report.findings}
    assert {
        "D-mass_file_modification",
        "D-ransom_note_drop",
        "D-recovery_inhibition",
        "D-sandbox_signatures",
    } <= ids


def test_parse_tolerates_malformed_report() -> None:
    report = parse_cape_report(
        {"behavior": {"summary": {"write_files": "oops"}}}, sha256=SHA, source="t"
    )
    assert report.files_written == 0
    assert report.findings == []


def test_local_store(tmp_path: Path) -> None:
    store = LocalReportStore(tmp_path)
    assert store.get(SHA) is None
    (tmp_path / f"{SHA}.json").write_text(json.dumps(CAPE_REPORT), encoding="utf-8")
    report = store.get(SHA)
    assert report is not None
    assert report.source.startswith("cape:")
