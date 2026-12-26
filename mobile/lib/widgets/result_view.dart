import 'package:flutter/material.dart';

import '../api/models.dart';
import 'score_ring.dart';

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

class ResultView extends StatelessWidget {
  const ResultView({
    super.key,
    required this.result,
    this.onAsk,
    this.quarantine,
  });

  final AnalysisResult result;

  /// Verilirse "Bu dosyayı sor" düğmesi gösterilir (sohbet asistanı).
  final VoidCallback? onAsk;

  /// Riskli sonuçta tavsiyenin altında gösterilen karantina düğmesi.
  final Widget? quarantine;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final style = RiskStyle.of(result.riskLevel);
    final probability = result.modelProbability;
    final score = result.riskScore;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Card(
          color: style.color,
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Row(
              children: [
                if (score != null)
                  ScoreRing(score: score)
                else
                  Icon(style.icon, color: Colors.white, size: 40),
                const SizedBox(width: 16),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        result.riskLevel.label,
                        style: theme.textTheme.headlineSmall?.copyWith(
                          color: Colors.white,
                          fontWeight: FontWeight.bold,
                        ),
                      ),
                      Text(
                        result.fileName,
                        style: theme.textTheme.bodyMedium?.copyWith(
                          color: Colors.white,
                        ),
                        overflow: TextOverflow.ellipsis,
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
        if (score != null) ...[
          const SizedBox(height: 4),
          Text(
            'Şüphe puanı 1-100: 1-19 güvenli · 20-49 belirsiz · 50-79 şüpheli · '
            '80-100 yüksek risk',
            style: theme.textTheme.bodySmall?.copyWith(color: theme.hintColor),
          ),
        ],
        const SizedBox(height: 8),
        Text(style.advice, style: theme.textTheme.titleSmall),
        if (quarantine != null) ...[const SizedBox(height: 8), quarantine!],
        if (onAsk != null) ...[
          const SizedBox(height: 8),
          OutlinedButton.icon(
            onPressed: onAsk,
            icon: const Icon(Icons.chat_bubble_outline),
            label: const Text('Bu dosyayı sor'),
          ),
        ],
        const SizedBox(height: 16),
        Text('Açıklama', style: theme.textTheme.titleMedium),
        const SizedBox(height: 4),
        Text(result.explanation),
        if (probability != null) ...[
          const SizedBox(height: 12),
          Text(
            'Model olasılığı: %${(probability * 100).round()}',
            style: theme.textTheme.bodyMedium,
          ),
        ],
        const SizedBox(height: 16),
        Text(
          'Bulgular (${result.findings.length})',
          style: theme.textTheme.titleMedium,
        ),
        if (result.findings.isEmpty)
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 8),
            child: Text('Teknik bulgu kaydedilmedi.'),
          )
        else
          for (final f in result.findings) _FindingTile(finding: f),
        if (result.details.isNotEmpty) ...[
          const SizedBox(height: 16),
          Text('Teknik ayrıntılar', style: theme.textTheme.titleMedium),
          const SizedBox(height: 4),
          for (final d in result.details)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 4),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    flex: 3,
                    child: Text(
                      d.label,
                      style: TextStyle(color: theme.hintColor),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(flex: 2, child: Text(d.value)),
                ],
              ),
            ),
        ],
        if (result.notes.isNotEmpty) ...[
          const SizedBox(height: 12),
          for (final n in result.notes)
            Text(
              n,
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.hintColor,
              ),
            ),
        ],
        const SizedBox(height: 12),
        SelectableText(
          'SHA-256: ${result.sha256}',
          style: theme.textTheme.bodySmall?.copyWith(fontFamily: 'monospace'),
        ),
      ],
    );
  }
}

class _FindingTile extends StatelessWidget {
  const _FindingTile({required this.finding});

  final Finding finding;

  static const _labels = {
    Severity.high: 'Yüksek',
    Severity.medium: 'Orta',
    Severity.low: 'Düşük',
    Severity.info: 'Bilgi',
  };

  static const _colors = {
    Severity.high: Color(0xFFC62828),
    Severity.medium: Color(0xFFB26A00),
    Severity.low: Color(0xFF546E7A),
    Severity.info: Color(0xFF78909C),
  };

  @override
  Widget build(BuildContext context) {
    final color = _colors[finding.severity]!;
    return ListTile(
      contentPadding: EdgeInsets.zero,
      dense: true,
      leading: Container(
        width: 64,
        padding: const EdgeInsets.symmetric(vertical: 4),
        decoration: BoxDecoration(
          border: Border.all(color: color),
          borderRadius: BorderRadius.circular(6),
        ),
        child: Text(
          _labels[finding.severity]!,
          textAlign: TextAlign.center,
          style: TextStyle(
            color: color,
            fontWeight: FontWeight.w600,
            fontSize: 12,
          ),
        ),
      ),
      title: Text(finding.description),
      subtitle: Text(
        finding.source == 'dynamic' ? 'Davranış raporu' : 'Dosya içeriği',
      ),
    );
  }
}
