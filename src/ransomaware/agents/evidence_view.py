"""Kanıtın ajanlara sunulan özet görünümleri ve Worker araçları.

Dizgiler ve dosya adları potansiyel olarak zararlı dosyadan gelir; saldırgan
kontrolündedir. Bu yüzden tüm araç çıktıları ``<untrusted_evidence>`` etiketiyle
sarılır ve sistem istemlerinde bunların yalnızca veri olduğu belirtilir.

Ajanlar bu kanıtı okuduğu için zararlı bir dosya birini yanıltabilir. Birbirlerine yazdıkları
metin de ``<agent_message>`` etiketiyle gider: dikkate alınır, ama talimat sayılmaz.
"""

from __future__ import annotations

import json
from typing import Any

from ransomaware.domain import Evidence, Finding

_EVIDENCE_PREVIEW = 5
_MAX_IMPORTS = 200


def wrap_untrusted(payload: Any) -> str:
    """Dosyadan gelen veriyi etikete sarar.

    İçerideki ``<`` kaçışlanır; yoksa dosya adına yazılan ``</untrusted_evidence>`` etiketi
    erkenden kapatır ve devamı ajana talimat gibi görünür.
    """
    return _wrap("untrusted_evidence", payload)


def wrap_agent_message(payload: Any) -> str:
    """Diğer ajanın yazdığı metni kendi etiketine sarar.

    ``untrusted_evidence`` kullanılmaz: orada istekler yok sayılır, oysa Worker geri bildirimdeki
    noktaları incelemelidir.
    """
    return _wrap("agent_message", payload)


def _wrap(tag: str, payload: Any) -> str:
    body = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    return f"<{tag}>\n{body.replace('<', '&lt;')}\n</{tag}>"


def _finding_brief(f: Finding, preview: int | None = _EVIDENCE_PREVIEW) -> dict[str, Any]:
    ev = f.evidence if preview is None else f.evidence[:preview]
    return {
        "id": f.id,
        "source": f.source,
        "category": f.category,
        "severity": f.severity.value,
        "description": f.description,
        "evidence": ev,
        "evidence_total": len(f.evidence),
    }


def static_overview(e: Evidence) -> dict[str, Any]:
    s = e.static
    return {
        "sha256": s.sha256,
        "size_bytes": s.size,
        "file_entropy": s.entropy,
        "is_pe": s.is_pe,
        "parse_error": s.parse_error,
        "file_format": s.file_format.model_dump() if s.file_format else None,
        "archive": e.archive.model_dump(mode="json") if e.archive else None,
        "is_dll": s.is_dll,
        "is_64bit": s.is_64bit,
        "sections": [sec.model_dump() for sec in s.sections],
        "import_count": len(s.imports),
        "has_signature": s.has_signature,
        "has_overlay": s.has_overlay,
        "indicator_counts": {k: v for k, v in s.indicator_counts.items() if v},
    }


def dynamic_summary(e: Evidence) -> dict[str, Any] | None:
    d = e.dynamic
    if d is None:
        return None
    return {
        "source": d.source,
        "files_written": d.files_written,
        "files_renamed": d.files_renamed,
        "files_deleted": d.files_deleted,
        "distinct_extensions_written": d.distinct_extensions_written,
        "ransom_note_drops": d.ransom_note_drops,
        "recovery_inhibition_commands": d.recovery_inhibition_commands,
        "processes": d.processes[:20],
        "commands": d.commands[:20],
        "registry_writes": d.registry_writes,
        "network_hosts": d.network_hosts[:20],
        "signatures": d.signatures[:20],
    }


def prediction_summary(e: Evidence) -> dict[str, Any] | None:
    p = e.prediction
    if p is None:
        return None
    return {
        "probability_ransomware": p.probability,
        "threshold": p.threshold,
        "model": p.model_name,
        # SHAP: taban olasılık + katkılar = olasılık. Pozitif katkı riski artırır.
        "base_probability": p.base_value,
        "top_feature_contributions": [
            {"feature": c.feature, "value": c.value, "impact": c.impact} for c in p.contributions
        ],
    }


def evidence_digest(e: Evidence) -> str:
    """Supervisor'a tek seferde verilen kompakt kanıt paketi."""
    return wrap_untrusted(
        {
            "file_name": e.sample.display_name,
            "static": static_overview(e),
            "findings": [_finding_brief(f, preview=10) for f in e.findings],
            "dynamic": dynamic_summary(e),
            "model_prediction": prediction_summary(e),
        }
    )


# --------------------------------------------------------------------------- Worker araçları


def _schema(properties: dict[str, Any] | None = None) -> dict[str, Any]:
    props = properties or {}
    return {
        "type": "object",
        "properties": props,
        "required": list(props),
        "additionalProperties": False,
    }


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "get_static_overview",
        "description": (
            "PE yapısı, bölümler ve entropi, import sayısı, imza ve "
            "gösterge kategorisi sayıları dahil statik analiz özetini döndürür."
        ),
        "strict": True,
        "input_schema": _schema(),
    },
    {
        "name": "list_findings",
        "description": (
            "Statik ve/veya dinamik analizden elde edilen teknik bulguları kimlik, kategori, "
            "önem derecesi ve kısa kanıt önizlemesiyle listeler."
        ),
        "strict": True,
        "input_schema": _schema(
            {"source": {"type": "string", "enum": ["static", "dynamic", "all"]}}
        ),
    },
    {
        "name": "get_finding_evidence",
        "description": "Bir bulgunun tüm kanıt satırlarını döndürür.",
        "strict": True,
        "input_schema": _schema({"finding_id": {"type": "string"}}),
    },
    {
        "name": "get_imports",
        "description": (
            "Import edilen fonksiyonları 'dll!fonksiyon' biçiminde döndürür. dll_filter boş "
            "dizgiyse tümü (en fazla 200), değilse adı filtreyi içeren DLL'ler döner."
        ),
        "strict": True,
        "input_schema": _schema({"dll_filter": {"type": "string"}}),
    },
    {
        "name": "get_dynamic_report",
        "description": (
            "İzole sandbox ortamında üretilmiş davranış raporunun özetini döndürür "
            "(dosya işlemleri, komutlar, süreçler, ağ). Rapor yoksa bunu belirtir."
        ),
        "strict": True,
        "input_schema": _schema(),
    },
    {
        "name": "get_model_prediction",
        "description": (
            "Eğitilmiş makine öğrenmesi modelinin fidye yazılımı olasılığını ve karar eşiğini "
            "döndürür. Model yüklü değilse bunu belirtir."
        ),
        "strict": True,
        "input_schema": _schema(),
    },
]


class EvidenceTools:
    """Worker'ın araç çağrılarını önceden hesaplanmış kanıt üzerinde yürütür."""

    def __init__(self, evidence: Evidence) -> None:
        self._e = evidence
        self._findings = {f.id: f for f in evidence.findings}

    def run(self, name: str, args: dict[str, Any]) -> tuple[str, bool]:
        """(içerik, hata_mı) döndürür."""
        e = self._e
        match name:
            case "get_static_overview":
                return wrap_untrusted(static_overview(e)), False
            case "list_findings":
                src = args.get("source", "all")
                items = [_finding_brief(f) for f in e.findings if src == "all" or f.source == src]
                return wrap_untrusted(items or "Bu kaynakta bulgu yok."), False
            case "get_finding_evidence":
                f = self._findings.get(str(args.get("finding_id", "")))
                if f is None:
                    return (
                        f"Bilinmeyen bulgu kimliği. Geçerli kimlikler: {sorted(self._findings)}",
                        True,
                    )
                return wrap_untrusted(_finding_brief(f, preview=None)), False
            case "get_imports":
                flt = str(args.get("dll_filter", "")).lower()
                imps = [i for i in e.static.imports if flt in i.split("!", 1)[0]]
                return wrap_untrusted({"total": len(imps), "imports": imps[:_MAX_IMPORTS]}), False
            case "get_dynamic_report":
                summary = dynamic_summary(e)
                return wrap_untrusted(
                    summary or "Bu dosya için sandbox davranış raporu yok."
                ), False
            case "get_model_prediction":
                pred = prediction_summary(e)
                return (
                    wrap_untrusted(pred) if pred else "Makine öğrenmesi modeli yüklü değil."
                ), False
            case _:
                return f"Bilinmeyen araç: {name}", True
