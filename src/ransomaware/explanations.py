"""Ajan metni kullanılmadığında kullanıcıya gösterilen açıklamalar."""

from __future__ import annotations

from ransomaware.domain import ArchiveReport, Evidence, FormatCategory, RiskLevel

DEFAULT_UNCERTAIN = (
    "Bu dosya hakkında güvenilir bir karar verecek kadar kanıt bulunamadı. "
    "Kaynağından emin değilseniz dosyayı çalıştırmayın."
)
# Karar kuralları ajanın önerdiği seviyeyi değiştirdiyse gösterilir; ajanın metni eski
# seviyeyi anlattığı için sonuçla çelişirdi (ör. "Şüpheli" sonucunda "dosya güvenli").
CORRECTED = {
    RiskLevel.UNCERTAIN: DEFAULT_UNCERTAIN,
    RiskLevel.SUSPICIOUS: "Dosyada şüpheli işaretler bulundu, ancak fidye yazılımı olduğu kesin "
    "değil. Kaynağından emin değilseniz dosyayı açmayın.",
    RiskLevel.HIGH_RISK: "Birbirinden bağımsız güçlü işaretler bu dosyanın fidye yazılımı "
    "olabileceğini gösteriyor. Dosyayı açmayın.",
}
# PE olmayan dosyalarda "belirsiz" sonucunun nedeni ve kullanıcının yapabileceği şey
_FORMAT_UNCERTAIN = {
    FormatCategory.SCRIPT: "Tehlikeli bir komut bulunmadı, ancak bu tür dosyalar açıldığında "
    "bilgisayarda işlem yapabilir. Kaynağına güvenmiyorsanız çalıştırmayın.",
    FormatCategory.ARCHIVE: "Bu arşiv türünün içine bakılamıyor. İçindekileri çalıştırmadan bir "
    "klasöre çıkarıp klasör taramasıyla kontrol edin.",
    FormatCategory.DOCUMENT: "Belgenin içeriği tam olarak denetlenemedi. Kaynağından emin "
    "değilseniz açmayın.",
    FormatCategory.UNKNOWN: "Dosyanın türü tanınmadığı için içeriği denetlenemedi. Kaynağından "
    "emin değilseniz açmayın.",
}


def format_explanation(evidence: Evidence, level: RiskLevel) -> str:
    """Windows programı olmayan dosyanın türünü ve kararın nedenini anlatır."""
    fmt = evidence.static.file_format
    if fmt is None:
        return DEFAULT_UNCERTAIN
    if evidence.archive is not None:
        why = _archive_reason(evidence.archive, level)
    elif level is RiskLevel.UNCERTAIN:
        why = _FORMAT_UNCERTAIN.get(fmt.category, DEFAULT_UNCERTAIN)
    elif level is RiskLevel.SAFE and fmt.category is FormatCategory.SCRIPT:
        why = (
            "Kod incelendi; dosyaları şifreleyen veya topluca değiştiren, başka program çalıştıran "
            "ya da kendini gizleyen bir bölüm bulunmadı."
        )
    elif level is RiskLevel.SAFE:
        why = "İçinde gizli program veya açılınca kendiliğinden çalışan içerik bulunmadı."
    else:
        why = "Dosyada tehlikeli olabilecek içerik bulundu; ayrıntılar bulgularda."
    return f"Tür: {fmt.label}. {why}"


def _archive_reason(a: ArchiveReport, level: RiskLevel) -> str:
    if level is RiskLevel.SAFE:
        return f"İçindeki {a.file_count} dosyanın hepsi incelendi, tehlikeli bir şey bulunmadı."
    if level is not RiskLevel.UNCERTAIN:
        return "İçinde tehlikeli olabilecek dosya var; ayrıntılar bulgularda."
    if a.encrypted:
        return (
            "Arşiv şifreli olduğu için içindekiler incelenemedi. "
            "Kaynağından emin değilseniz açmayın."
        )
    if not a.complete:
        return (
            f"İçindeki {a.file_count} dosyadan {a.inspected_count} tanesi incelenebildi. "
            "Kaynağından emin değilseniz açmayın."
        )
    return (
        "İçindeki dosyalar incelendi; tehlikeli bir şey bulunmadı, ancak bazıları hakkında kesin "
        "karar verilemedi. Kaynağından emin değilseniz açmayın."
    )
