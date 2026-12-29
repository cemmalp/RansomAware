"""Kullanıcıya gösterilen 1-100 şüphe puanı.

``decision.risk_score`` ham puanı verir (model olasılığı ile güçlü bulguların yüksek olanı).
Burada ham puan, kararın gösterilen aralığına orantılı olarak taşınır: aynı karardaki
dosyaların riskçe sırası korunur. Aralıklar yalnızca gösterimdir; kararı ve model eşiklerini
değiştirmez.

``decision.py`` link kontrolü makinesine de kopyalandığı için ayrı durur: gösterilen aralıklar
değişince makineyi yeniden kurmak gerekmez.
"""

from __future__ import annotations

from ransomaware.decision import SCORE_BANDS as _RAW_BANDS
from ransomaware.decision import risk_score
from ransomaware.domain import Evidence, RiskLevel

# Uygulamadaki `RiskLevel` aralıklarıyla aynı olmalıdır (mobile/lib/api/models.dart).
SHOWN_BANDS: dict[RiskLevel, tuple[int, int]] = {
    RiskLevel.SAFE: (1, 45),
    RiskLevel.UNCERTAIN: (46, 65),
    RiskLevel.SUSPICIOUS: (66, 80),
    RiskLevel.HIGH_RISK: (81, 100),
}


def shown_score(level: RiskLevel, evidence: Evidence) -> int:
    """Kararın gösterilen aralığı içindeki puanı; sayı ile yazı hiçbir zaman çelişmez."""
    raw_low, raw_high = _RAW_BANDS[level]
    low, high = SHOWN_BANDS[level]
    share = (risk_score(level, evidence) - raw_low) / (raw_high - raw_low)
    return low + round(share * (high - low))
