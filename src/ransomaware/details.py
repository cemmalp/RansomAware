"""Ayrıntılı taramada kullanıcıya gösterilen teknik özet.

Yalnızca ölçülen değerler yer alır; dosyadan çıkarılan ham dizgiler ve sunucu yolları eklenmez.
"""

from __future__ import annotations

from datetime import UTC, datetime

from ransomaware.domain import Evidence
from ransomaware.static.indicators import CATEGORIES, PACKED_SECTION_ENTROPY


def technical_details(e: Evidence) -> list[tuple[str, str]]:
    s = e.static
    rows: list[tuple[str, str]] = [("Dosya türü", _file_type(e))]
    rows.append(("Entropi (karmaşıklık)", f"{s.entropy:.2f} / 8"))

    if s.is_pe:
        rows.append(
            ("Dijital imza", "Var (geçerliliği doğrulanmadı)" if s.has_signature else "Yok")
        )
        if s.compile_timestamp:
            rows.append(("Derlenme tarihi (dosyanın beyanı)", _date(s.compile_timestamp)))
        packed = sum(x.entropy >= PACKED_SECTION_ENTROPY and x.raw_size > 0 for x in s.sections)
        rows.append(("Bölümler", f"{len(s.sections)} bölüm, {packed} tanesi sıkıştırılmış/şifreli"))
        rows.append(("Kullandığı Windows işlevi", str(len(s.imports))))
        for cat in CATEGORIES:
            n = s.indicator_counts.get(cat.key, 0)
            rows.append((cat.description, f"{n} işaret" if n else "Bulunmadı"))
    elif s.file_format is not None:
        rows.append(("İçerik denetimi", "Tamamlandı" if s.file_format.inspected else "Sınırlı"))

    if e.archive is not None:
        a = e.archive
        rows.append(("Arşivdeki dosyalar", f"{a.file_count} dosya, {a.inspected_count} incelendi"))
        rows.append(("Arşivdeki riskli dosyalar", str(a.risky_count)))

    if e.prediction is not None:
        rows.append(("Model", f"%{e.prediction.probability * 100:.0f} ({e.prediction.model_name})"))
    rows.append(("Davranış raporu", e.dynamic.source if e.dynamic else "Yok"))
    return rows


def _file_type(e: Evidence) -> str:
    s = e.static
    if s.is_pe:
        kind = "Windows kitaplığı (DLL)" if s.is_dll else "Windows programı"
        return f"{kind}, {'64' if s.is_64bit else '32'} bit"
    return s.file_format.label if s.file_format else "Bilinmiyor"


def _date(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, UTC).strftime("%d.%m.%Y")
