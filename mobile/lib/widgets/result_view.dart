import 'package:flutter/material.dart';

import '../api/models.dart';
import 'layout.dart';
import 'risk_style.dart';
import 'score_ring.dart';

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
    final type = theme.textTheme;
    final probability = result.modelProbability;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _Verdict(result: result, onAsk: onAsk, quarantine: quarantine),
        _Section(
          'Açıklama',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(result.explanation),
              if (probability != null) ...[
                const SizedBox(height: 8),
                Text(
                  'Model olasılığı: %${(probability * 100).round()}',
                  style: type.bodySmall,
                ),
              ],
            ],
          ),
        ),
        _Section(
          'Bulgular (${result.findings.length})',
          child: result.findings.isEmpty
              ? Text('Teknik bulgu kaydedilmedi.', style: type.bodySmall)
              : PanelList(
                  children: [
                    for (final f in result.findings) _FindingRow(finding: f),
                  ],
                ),
        ),
        if (result.details.isNotEmpty)
          _Section(
            'Teknik ayrıntılar',
            child: PanelList(
              children: [
                for (final d in result.details)
                  Padding(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 16,
                      vertical: 8,
                    ),
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Expanded(
                          child: Text(
                            d.label,
                            style: TextStyle(color: theme.hintColor),
                          ),
                        ),
                        const SizedBox(width: 16),
                        Expanded(child: Text(d.value)),
                      ],
                    ),
                  ),
              ],
            ),
          ),
        const SizedBox(height: 24),
        for (final n in result.notes)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Text(n, style: type.bodySmall),
          ),
        SelectableText('SHA-256: ${result.sha256}', style: type.bodySmall),
      ],
    );
  }
}

/// Karar, puan ve ne yapılması gerektiği.
class _Verdict extends StatelessWidget {
  const _Verdict({required this.result, this.onAsk, this.quarantine});

  final AnalysisResult result;
  final VoidCallback? onAsk;
  final Widget? quarantine;

  @override
  Widget build(BuildContext context) {
    final type = Theme.of(context).textTheme;
    final style = RiskStyle.of(result.riskLevel);
    final color = style.color(context);
    final score = result.riskScore;
    return Panel(
      padding: const EdgeInsets.all(20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              if (score != null)
                ScoreRing(score: score, color: color)
              else
                Icon(style.icon, color: color, size: 40),
              const SizedBox(width: 20),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      result.riskLevel.label,
                      style: type.headlineSmall?.copyWith(color: color),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      result.fileName,
                      style: type.bodyMedium,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ],
                ),
              ),
            ],
          ),
          if (score != null) ...[
            const SizedBox(height: 20),
            ScoreScale(score: score, color: color),
          ],
          const SizedBox(height: 16),
          Text(style.advice),
          if (quarantine != null || onAsk != null) ...[
            const SizedBox(height: 16),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                ?quarantine,
                if (onAsk != null)
                  OutlinedButton(
                    onPressed: onAsk,
                    child: const Text('Bu dosyayı sor'),
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}

class _Section extends StatelessWidget {
  const _Section(this.title, {required this.child});

  final String title;
  final Widget child;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: 24),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(title, style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 8),
        child,
      ],
    ),
  );
}

class _FindingRow extends StatelessWidget {
  const _FindingRow({required this.finding});

  final Finding finding;

  @override
  Widget build(BuildContext context) {
    final type = Theme.of(context).textTheme;
    final neutral = RiskStyle.of(RiskLevel.uncertain).color(context);
    final (label, color) = switch (finding.severity) {
      Severity.high => (
        'Yüksek',
        RiskStyle.of(RiskLevel.highRisk).color(context),
      ),
      Severity.medium => (
        'Orta',
        RiskStyle.of(RiskLevel.suspicious).color(context),
      ),
      Severity.low => ('Düşük', neutral),
      Severity.info => ('Bilgi', neutral),
    };
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 72,
            child: Align(
              alignment: Alignment.topLeft,
              child: Tag(label, color: color),
            ),
          ),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(finding.description),
                Text(
                  finding.source == 'dynamic'
                      ? 'Davranış raporu'
                      : 'Dosya içeriği',
                  style: type.bodySmall,
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
