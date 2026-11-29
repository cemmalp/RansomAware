"""Çok kaynaklı etiket doğrulama (MalwareBazaar ``vendor_intel``).

MalwareBazaar imzaları/etiketleri topluluk tarafından girilir ve hatalı olabilir (ör. "LockBit"
etiketli bir eğitim amaçlı locker). Bu modül her örnek için bağımsız analiz firmalarının aile
adlarını toplar ve labels.csv'deki aileyle karşılaştırır.

Bu bilgiler **yalnızca etiket kalitesi** içindir; hiçbir zaman özellik veya ajan kanıtı olmaz
(aksi hâlde model başkasının kararını ezberler).

Kullanılan alanlar (MalwareBazaar get_info, 2026-11 itibarıyla gözlenen biçim):

* ANY.RUN ``malware_family`` · Intezer ``family_name`` · Triage ``malware_family``
* VMRay ``malware_family`` · CAPE ``detection`` · CERT-PL_MWDB ``detection``
* ReversingLabs ``threat_name`` — yalnızca ``<platform>.Ransomware.<Aile>`` biçimindeyse aile oyu
  sayılır; ``Win64.Trojan.AdvML`` gibi genel adlar çekimser kalır.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict

_FAMILY_FIELDS: dict[str, str] = {
    "ANY.RUN": "malware_family",
    "Intezer": "family_name",
    "Triage": "malware_family",
    "VMRay": "malware_family",
    "CAPE": "detection",
    "CERT-PL_MWDB": "detection",
}
# Aile adı olmayan, karar/kategori bildiren değerler → çekimser.
_GENERIC = {
    "",
    "malware",
    "malicious",
    "suspicious",
    "generic",
    "unknown",
    "trojan",
    "ransomware",
    "ransom",
    "locker",
    "clean",
}
_NOISE_TOKENS = {"ransomware", "ransomare", "ransom", "win", "win32", "win64", "auto", "family"}


class LabelStatus(StrEnum):
    verified = "verified"  # yeterli sayıda firma aynı aileyi söylüyor, çoğunluk uyumlu
    conflict = "conflict"  # firmaların çoğu başka bir aile söylüyor
    unverified = "unverified"  # yeterli bağımsız aile bilgisi yok


class LabelCheck(BaseModel):
    model_config = ConfigDict(frozen=True)

    sha256: str
    family: str
    status: LabelStatus
    agree: list[str]
    disagree: dict[str, str]


def normalize_family(name: str) -> str:
    """'Akira Ransomware' → 'akira', 'LockBit 3.0' → 'lockbit30', 'win_akira_auto' → 'akira'."""
    tokens = re.split(r"[^a-z0-9]+", name.lower())
    return "".join(t for t in tokens if t not in _NOISE_TOKENS)


def _rl_family(threat_name: str) -> str | None:
    parts = threat_name.split(".")
    if len(parts) >= 3 and parts[1].lower() == "ransomware":
        return parts[-1]
    return None


def vendor_families(vendor_intel: Mapping[str, Any]) -> dict[str, str]:
    """Firma → ham aile adı (yalnızca aile bildiren firmalar)."""
    out: dict[str, str] = {}
    for vendor, value in vendor_intel.items():
        entries = value if isinstance(value, list) else [value]
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            name: Any = None
            if vendor == "ReversingLabs" and isinstance(entry.get("threat_name"), str):
                name = _rl_family(entry["threat_name"])
            elif vendor in _FAMILY_FIELDS:
                name = entry.get(_FAMILY_FIELDS[vendor])
            if isinstance(name, str) and normalize_family(name) not in _GENERIC:
                out[vendor] = name
                break
    return out


def family_matches(expected: str, vendor_name: str) -> bool:
    """'lockbit' ↔ 'LockBit 3.0' / 'LockBitBlack' / 'Win32.Ransomware.Lockbit' eşleşir."""
    want = normalize_family(expected)
    got = normalize_family(vendor_name)
    return bool(want) and (want in got or (len(got) >= 4 and got in want))


def check_label(
    sha256: str, family: str, vendor_intel: Mapping[str, Any], *, min_agree: int = 2
) -> LabelCheck:
    agree: list[str] = []
    disagree: dict[str, str] = {}
    for vendor, name in sorted(vendor_families(vendor_intel).items()):
        if family_matches(family, name):
            agree.append(vendor)
        else:
            disagree[vendor] = name
    if len(agree) >= min_agree and len(agree) > len(disagree):
        status = LabelStatus.verified
    elif len(disagree) > len(agree):
        status = LabelStatus.conflict
    else:
        status = LabelStatus.unverified
    return LabelCheck(sha256=sha256, family=family, status=status, agree=agree, disagree=disagree)
