"""Deterministik karar kuralları.

Ajanlar veya model ne önerirse önersin, "güvenli" sonucu ancak kanıt bunu
desteklediğinde verilir; "şüpheli" sonucu ise model ve birbirinden bağımsız güçlü bulgular
aynı yönü gösterdiğinde "yüksek risk"e yükseltilir. En az iki farklı türde güçlü bulgu varsa
sonuç hiçbir zaman "şüpheli"nin altında kalmaz: model tanımadığı bir sürüme düşük olasılık
verebilir (bkz. experiments/akira_genis.md).

Riski azaltan tek kural: bir Windows programında hiç yüksek önemli bulgu yoksa
"yüksek risk" önerisi "şüpheli"ye indirilir. Model, paketlenmiş (UPX vb.) güvenli
programları yalnızca bölüm entropisine bakarak yüksek risk sayabiliyor
(bkz. experiments/upx_paketleme.md); dosya yine işaretli kalır, kaçırılmaz.
"""

from __future__ import annotations

from ransomaware.config import Settings
from ransomaware.domain import Evidence, FormatCategory, ModelPrediction, RiskLevel, Severity

# "Şüpheli"yi "yüksek risk"e yükseltmek için gereken, farklı kategorideki yüksek önemli bulgu
MIN_CORROBORATING_CATEGORIES = 2

# Kullanıcıya gösterilen 1-100 şüphe puanının seviyelere göre aralıkları
SCORE_BANDS: dict[RiskLevel, tuple[int, int]] = {
    RiskLevel.SAFE: (1, 19),
    RiskLevel.UNCERTAIN: (20, 49),
    RiskLevel.SUSPICIOUS: (50, 79),
    RiskLevel.HIGH_RISK: (80, 100),
}
# Farklı türdeki güçlü bulgu sayısının (0, 1, 2, ...) puana karşılığı
_FINDING_SCORES = (0, 50, 80, 90, 96)
# Model sonucu ve güçlü bulgu yokken "belirsiz" puanı: düşük görünüp güven vermemeli
_NO_EVIDENCE_SCORE = 40


def _high_categories(evidence: Evidence) -> list[str]:
    return sorted({f.category for f in evidence.findings if f.severity is Severity.HIGH})


def risk_score(level: RiskLevel, evidence: Evidence) -> int:
    """Verilmiş kararın 1-100 arası şüphe puanı.

    Model olasılığı ile güçlü bulguların yüksek olanıdır ve her zaman kararın aralığında kalır;
    böylece sayı ile yazı çelişmez. Puan bir olasılık değildir ve kararı değiştirmez.
    """
    strong = len(_high_categories(evidence))
    score = _FINDING_SCORES[min(strong, len(_FINDING_SCORES) - 1)]
    if evidence.prediction is not None:
        score = max(score, round(evidence.prediction.probability * 100))
    elif not strong:
        score = _NO_EVIDENCE_SCORE
    low, high = SCORE_BANDS[level]
    # Modelin bakmadığı temiz dosyada (resim, metin) elde kuşku nedeni yoktur.
    if level is RiskLevel.SAFE and evidence.prediction is None:
        return low
    return min(max(score, low), high)


def model_policy(prediction: ModelPrediction | None, s: Settings) -> RiskLevel:
    """Yalnızca model olasılığına dayalı taban çizgisi (deneylerde karşılaştırma için)."""
    if prediction is None:
        return RiskLevel.UNCERTAIN
    p = prediction.probability
    if p >= s.high_risk_threshold:
        return RiskLevel.HIGH_RISK
    if p >= prediction.threshold:
        return RiskLevel.SUSPICIOUS
    if p < s.safe_threshold:
        return RiskLevel.SAFE
    return RiskLevel.UNCERTAIN


def format_policy(evidence: Evidence) -> RiskLevel:
    """PE olmayan dosyalar için kural tabanlı karar; model bu türlerle eğitilmedi."""
    high = {f.category for f in evidence.findings if f.severity is Severity.HIGH}
    fmt = evidence.static.file_format
    passive = fmt is not None and fmt.category is FormatCategory.PASSIVE
    archive = evidence.archive
    if archive is not None and archive.worst is RiskLevel.HIGH_RISK:
        return RiskLevel.HIGH_RISK
    if len(high) >= MIN_CORROBORATING_CATEGORIES and not passive:
        return RiskLevel.HIGH_RISK
    if high or any(f.severity is Severity.MEDIUM for f in evidence.findings):
        return RiskLevel.SUSPICIOUS
    clean_archive = archive is not None and archive.complete and archive.worst is RiskLevel.SAFE
    cleared = clean_archive or (fmt is not None and fmt.inspected)
    return RiskLevel.SAFE if cleared else RiskLevel.UNCERTAIN


def baseline_level(evidence: Evidence, s: Settings) -> RiskLevel:
    """Ajan olmadan, model veya biçim kurallarıyla verilen ve denetimden geçmiş karar."""
    proposed = (
        model_policy(evidence.prediction, s) if evidence.static.is_pe else format_policy(evidence)
    )
    return apply_guardrails(proposed, evidence, s)[0]


def apply_guardrails(
    proposed: RiskLevel, evidence: Evidence, s: Settings
) -> tuple[RiskLevel, list[str]]:
    if proposed is RiskLevel.SUSPICIOUS:
        return _corroborate(evidence)
    if proposed is RiskLevel.HIGH_RISK:
        return _require_strong_finding(evidence)
    strong = _high_categories(evidence)
    if len(strong) >= MIN_CORROBORATING_CATEGORIES:
        return RiskLevel.SUSPICIOUS, [
            f"Dosyada {len(strong)} farklı türde güçlü bulgu var ({', '.join(strong)}); "
            "bu yüzden sonuç en az şüpheli sayıldı."
        ]
    if proposed is not RiskLevel.SAFE:
        return proposed, []

    reasons: list[str] = []
    is_pe = evidence.static.is_pe
    if not is_pe and format_policy(evidence) is not RiskLevel.SAFE:
        reasons.append("Bu dosya türünün içeriği temiz olarak doğrulanamadı.")
    high = [f.id for f in evidence.findings if f.severity is Severity.HIGH]
    if high:
        reasons.append(f"Yüksek önemli bulgular varken güvenli denemez: {', '.join(high)}.")
    pred = evidence.prediction
    if not is_pe:
        pass  # model yalnızca PE dosyalarını değerlendirir
    elif pred is None:
        reasons.append("Makine öğrenmesi modeli sonucu yok; güvenli kararı doğrulanamadı.")
    elif pred.probability >= s.safe_threshold:
        reasons.append(
            f"Model olasılığı ({pred.probability:.2f}) güvenli eşiğinin "
            f"({s.safe_threshold:.2f}) üzerinde."
        )

    return (RiskLevel.UNCERTAIN, reasons) if reasons else (RiskLevel.SAFE, [])


def _require_strong_finding(evidence: Evidence) -> tuple[RiskLevel, list[str]]:
    """Windows programında yüksek önemli bulgu yoksa "yüksek risk" kararı verilmez."""
    if not evidence.static.is_pe or any(f.severity is Severity.HIGH for f in evidence.findings):
        return RiskLevel.HIGH_RISK, []
    return RiskLevel.SUSPICIOUS, [
        "Fidye yazılımına özgü güçlü bir bulgu yok; dosya paketlenmiş ya da şifrelenmiş "
        "görünüyor olabilir. Bu yüzden yüksek risk yerine şüpheli denildi."
    ]


def _corroborate(evidence: Evidence) -> tuple[RiskLevel, list[str]]:
    """Model zararlı diyorsa ve en az iki farklı türde güçlü bulgu varsa riski yükseltir."""
    pred = evidence.prediction
    categories = _high_categories(evidence)
    if (
        pred is None
        or pred.probability < pred.threshold
        or len(categories) < MIN_CORROBORATING_CATEGORIES
    ):
        return RiskLevel.SUSPICIOUS, []
    return RiskLevel.HIGH_RISK, [
        f"Model olasılığı ({pred.probability:.2f}) ve birbirinden bağımsız "
        f"{len(categories)} güçlü bulgu türü aynı yönü gösteriyor: {', '.join(categories)}."
    ]
