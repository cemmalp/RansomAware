"""Model özelliklerinin kullanıcıya gösterilen Türkçe adları ve değer biçimleri."""

from __future__ import annotations

import math

from ransomaware.static.indicators import CATEGORIES

_LABELS: dict[str, str] = {
    "size_log": "Dosya boyutu",
    "entropy": "Dosyanın genel entropisi (karmaşıklık)",
    "is_pe": "Windows programı olması",
    "is_dll": "Kitaplık (DLL) olması",
    "is_64bit": "64 bit olması",
    "num_sections": "Bölüm sayısı",
    "max_section_entropy": "En karmaşık bölümün entropisi",
    "mean_section_entropy": "Bölümlerin ortalama entropisi",
    "num_exec_sections": "Çalıştırılabilir bölüm sayısı",
    "num_wx_sections": "Hem yazılabilir hem çalıştırılabilir bölüm sayısı",
    "num_imports": "Kullandığı Windows işlevi sayısı",
    "num_import_dlls": "Kullandığı kitaplık sayısı",
    "has_signature": "Dijital imza",
    "has_overlay": "Dosya sonuna eklenmiş veri",
    "has_dynamic": "Davranış raporu",
    "dyn_files_written_log": "Yazdığı dosya sayısı (davranış)",
    "dyn_files_renamed_log": "Yeniden adlandırdığı dosya sayısı (davranış)",
    "dyn_files_deleted_log": "Sildiği dosya sayısı (davranış)",
    "dyn_distinct_extensions": "Yazdığı farklı uzantı sayısı (davranış)",
    "dyn_ransom_note_drops": "Bıraktığı fidye notu (davranış)",
    "dyn_recovery_inhibition": "Yedek silme komutları (davranış)",
    "dyn_num_processes": "Başlattığı süreç sayısı (davranış)",
    "dyn_num_network_hosts": "Bağlandığı sunucu sayısı (davranış)",
    "dyn_num_signatures": "Davranış imzası sayısı",
    **{f"ind_{c.key}": c.description for c in CATEGORIES},
}
_FLAGS = {"is_pe", "is_dll", "is_64bit", "has_signature", "has_overlay", "has_dynamic"}
_LOG_COUNTS = {"dyn_files_written_log", "dyn_files_renamed_log", "dyn_files_deleted_log"}


def feature_label(name: str) -> str:
    return _LABELS.get(name, name)


def format_value(name: str, value: float) -> str:
    """Özelliğin bu dosyadaki değerini okunur biçimde verir."""
    if name in _FLAGS:
        return "Var" if value >= 0.5 else "Yok"
    if name == "size_log":
        return _size(math.expm1(value))
    if name in _LOG_COUNTS:
        return str(round(math.expm1(value)))
    if "entropy" in name:
        return f"{value:.2f} / 8"
    if name.startswith("ind_"):
        n = round(value)
        return f"{n} işaret" if n else "Bulunmadı"
    return f"{value:g}"


def _size(n: float) -> str:
    for unit in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"
