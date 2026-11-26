"""Deterministik karar kuralları.

Ajanlar veya model ne önerirse önersin, "güvenli" sonucu ancak kanıt bunu
desteklediğinde verilir. Bu kurallar yalnızca "güvenli" önerisini düşürür;
hiçbir zaman riski azaltmaz.
"""

from __future__ import annotations

from ransomaware.config import Settings
from ransomaware.domain import Evidence, ModelPrediction, RiskLevel, Severity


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


def apply_guardrails(
    proposed: RiskLevel, evidence: Evidence, s: Settings
) -> tuple[RiskLevel, list[str]]:
    if proposed is not RiskLevel.SAFE:
        return proposed, []

    reasons: list[str] = []
    if not evidence.static.is_pe and evidence.dynamic is None:
        reasons.append("Dosya PE biçiminde değil ve davranış raporu yok; güvenli denemez.")
    high = [f.id for f in evidence.findings if f.severity is Severity.HIGH]
    if high:
        reasons.append(f"Yüksek önemli bulgular varken güvenli denemez: {', '.join(high)}.")
    pred = evidence.prediction
    if pred is None:
        reasons.append("Makine öğrenmesi modeli sonucu yok; güvenli kararı doğrulanamadı.")
    elif pred.probability >= s.safe_threshold:
        reasons.append(
            f"Model olasılığı ({pred.probability:.2f}) güvenli eşiğinin "
            f"({s.safe_threshold:.2f}) üzerinde."
        )

    return (RiskLevel.UNCERTAIN, reasons) if reasons else (RiskLevel.SAFE, [])
