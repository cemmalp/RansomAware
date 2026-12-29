import 'package:flutter/material.dart';

import '../folder_comparison.dart';
import '../folder_summary.dart';
import '../format.dart';
import '../history.dart';
import 'folder_changes.dart';
import 'folder_results.dart';
import 'layout.dart';
import 'risk_style.dart';
import 'score_ring.dart';

/// Klasör taramasının kısa özeti; tarama bitince ve geçmişte aynı görünür.
class FolderSummaryView extends StatelessWidget {
  const FolderSummaryView({
    super.key,
    required this.record,
    required this.onOpen,
    this.action,
    this.previous,
    this.firstScan = false,
    this.quarantined = const {},
    this.quarantine,
  });

  final FolderRecord record;

  /// Aynı klasörün önceki taraması; varsa farklar gösterilir.
  final FolderRecord? previous;

  /// Geçmişe bakıldı ve bu klasörün önceki taraması bulunamadı.
  final bool firstScan;

  /// Taramadan sonra karantinaya alınan dosyalar; karar kalan dosyalara göre verilir.
  final Set<String> quarantined;

  /// Riskli dosyalar için karantina düğmesi ve durumu.
  final Widget? quarantine;
  final void Function(FolderEntry entry) onOpen;

  /// Karar kutusunun altındaki düğme (ör. "Bütün dosyalar").
  final Widget? action;

  static const _maxRisky = 5;
  static const _maxTypes = 5;

  @override
  Widget build(BuildContext context) {
    final rest = quarantined.isEmpty ? record : record.without(quarantined);
    final summary = FolderSummary(rest, quarantined: quarantined.length);
    final type = Theme.of(context).textTheme;
    final color = RiskStyle.of(summary.verdict).color(context);
    final notes = [
      if (record.truncated)
        'Klasörde daha fazla dosya var; yalnızca ilk ${record.total} dosya tarandı.',
      if (record.unreadable > 0)
        '${record.unreadable} öğeye erişilemediği için taranmadı.',
      if (record.errorCount > 0) '${record.errorCount} dosya incelenemedi.',
    ];

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Panel(
          padding: const EdgeInsets.all(20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Column(
                    children: [
                      ScoreRing(
                        score: summary.score,
                        color: color,
                        label: 'Güvenlik puanı',
                      ),
                      const SizedBox(height: 6),
                      Text('Güvenlik puanı', style: type.labelSmall),
                    ],
                  ),
                  const SizedBox(width: 20),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          summary.title,
                          style: type.titleLarge?.copyWith(color: color),
                        ),
                        const SizedBox(height: 4),
                        Text(summary.reason),
                      ],
                    ),
                  ),
                ],
              ),
              for (final note in notes) ...[
                const SizedBox(height: 12),
                Text(note, style: type.bodySmall),
              ],
              if (quarantine != null) ...[
                const SizedBox(height: 16),
                quarantine!,
              ],
              if (action != null) ...[const SizedBox(height: 12), action!],
            ],
          ),
        ),
        const SizedBox(height: 16),
        RiskSummary(count: rest.count, errorCount: rest.errorCount),
        if (previous case final previous?) ...[
          const SizedBox(height: 24),
          FolderChanges(FolderComparison(previous, record)),
        ],
        if (summary.risky.isNotEmpty) ...[
          const SizedBox(height: 24),
          Text('Önce bunlara bakın', style: type.titleMedium),
          const SizedBox(height: 8),
          PanelList(
            children: [
              for (final f in summary.risky.take(_maxRisky))
                FolderFileTile(
                  path: f.path,
                  level: f.level,
                  onTap: f.result == null ? null : () => onOpen(f),
                ),
            ],
          ),
          if (summary.risky.length > _maxRisky) ...[
            const SizedBox(height: 6),
            Text(
              've ${summary.risky.length - _maxRisky} riskli dosya daha',
              style: type.bodySmall,
            ),
          ],
        ],
        if (summary.uncertainTypes.isNotEmpty) ...[
          const SizedBox(height: 24),
          Text('Belirsiz kalan dosya türleri', style: type.titleMedium),
          const SizedBox(height: 8),
          PanelList(
            children: [
              for (final (name, count) in summary.uncertainTypes.take(
                _maxTypes,
              ))
                _Fact(name, '$count dosya'),
              if (summary.uncertainTypes.length > _maxTypes)
                _Fact(
                  'diğer türler',
                  '${summary.uncertainTypes.skip(_maxTypes).fold(0, (n, t) => n + t.$2)} dosya',
                ),
            ],
          ),
        ],
        const SizedBox(height: 24),
        Text('Tarama bilgisi', style: type.titleMedium),
        const SizedBox(height: 8),
        PanelList(
          children: [
            _Fact('Klasör', record.name),
            _Fact(
              'Taranan dosya',
              record.complete
                  ? '${record.files.length}'
                  : '${record.files.length} / ${record.total} (yarıda kaldı)',
            ),
            if (record.duration case final d?) _Fact('Süre', formatDuration(d)),
            _Fact('Tarih', formatDateTime(record.scannedAt)),
            if (firstScan)
              const _Fact(
                'Önceki tarama',
                'Yok, bir sonrakiyle karşılaştırılır',
              ),
          ],
        ),
      ],
    );
  }
}

class _Fact extends StatelessWidget {
  const _Fact(this.label, this.value);

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
    child: Row(
      children: [
        Text(label),
        const SizedBox(width: 16),
        Expanded(
          child: Text(
            value,
            textAlign: TextAlign.end,
            style: TextStyle(color: Theme.of(context).hintColor),
          ),
        ),
      ],
    ),
  );
}
