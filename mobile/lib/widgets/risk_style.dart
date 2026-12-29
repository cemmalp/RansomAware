import 'package:flutter/material.dart';

import '../api/models.dart';

/// Risk seviyesine göre renk, ikon ve kullanıcıya önerilen davranış.
class RiskStyle {
  const RiskStyle._(this._light, this._dark, this.icon, this.advice);

  final Color _light;
  final Color _dark;
  final IconData icon;
  final String advice;

  /// Açık ve koyu temada okunaklı kalan tonu.
  Color color(BuildContext context) =>
      Theme.of(context).brightness == Brightness.dark ? _dark : _light;

  static RiskStyle of(RiskLevel level) => switch (level) {
    RiskLevel.safe => const RiskStyle._(
      Color(0xFF1E7A46),
      Color(0xFF63C68C),
      Icons.check_circle_outline,
      'Belirgin bir fidye yazılımı işareti bulunmadı. Yine de yalnızca güvendiğiniz '
      'kaynaklardan gelen dosyaları açın.',
    ),
    RiskLevel.suspicious => const RiskStyle._(
      Color(0xFF9A5B00),
      Color(0xFFF0B04C),
      Icons.warning_amber_rounded,
      'Dosyada şüpheli özellikler var. Gönderen kişiyi başka bir yoldan doğrulamadan açmayın.',
    ),
    RiskLevel.highRisk => const RiskStyle._(
      Color(0xFFB9271C),
      Color(0xFFFF7D70),
      Icons.dangerous_outlined,
      'Bu dosya büyük olasılıkla zararlı. Açmayın, başkasına iletmeyin ve silin.',
    ),
    // Karar verilemedi; bu yüzden renk değil, nötr ton kullanılır.
    RiskLevel.uncertain => const RiskStyle._(
      Color(0xFF55606E),
      Color(0xFFADB7C4),
      Icons.help_outline,
      'Güvenli olduğuna karar verecek kadar kanıt yok. Kaynağından emin değilseniz açmayın.',
    ),
  };
}

/// Renkli kısa etiket (ör. risk seviyesi veya bulgu önemi).
class Tag extends StatelessWidget {
  const Tag(this.text, {super.key, required this.color});

  Tag.risk(BuildContext context, RiskLevel level, {super.key})
    : text = level.label,
      color = RiskStyle.of(level).color(context);

  final String text;
  final Color color;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
    decoration: BoxDecoration(
      color: color.withValues(alpha: 0.12),
      borderRadius: BorderRadius.circular(4),
    ),
    child: Text(
      text,
      style: Theme.of(context).textTheme.labelSmall
          ?.copyWith(color: color, fontWeight: FontWeight.w600),
    ),
  );
}
