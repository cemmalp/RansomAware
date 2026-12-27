import 'package:flutter/material.dart';

import '../api/models.dart';

/// Risk seviyesine göre renk, ikon ve kullanıcıya önerilen davranış.
class RiskStyle {
  const RiskStyle(this.color, this.icon, this.advice);

  final Color color;
  final IconData icon;
  final String advice;

  static RiskStyle of(RiskLevel level) => switch (level) {
    RiskLevel.safe => const RiskStyle(
      Color(0xFF2E7D32),
      Icons.verified_user_outlined,
      'Belirgin bir fidye yazılımı işareti bulunmadı. Yine de yalnızca güvendiğiniz '
      'kaynaklardan gelen dosyaları açın.',
    ),
    RiskLevel.suspicious => const RiskStyle(
      Color(0xFFB26A00),
      Icons.report_outlined,
      'Dosyada şüpheli özellikler var. Gönderen kişiyi başka bir yoldan doğrulamadan açmayın.',
    ),
    RiskLevel.highRisk => const RiskStyle(
      Color(0xFFC62828),
      Icons.dangerous_outlined,
      'Bu dosya büyük olasılıkla zararlı. Açmayın, başkasına iletmeyin ve silin.',
    ),
    RiskLevel.uncertain => const RiskStyle(
      Color(0xFF6A1B9A),
      Icons.help_outline,
      'Güvenli olduğuna karar verecek kadar kanıt yok. Kaynağından emin değilseniz açmayın.',
    ),
  };
}
