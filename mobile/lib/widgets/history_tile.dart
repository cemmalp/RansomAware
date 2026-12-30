import 'package:flutter/material.dart';

import '../api/models.dart';
import '../folder_comparison.dart';
import '../folder_summary.dart';
import '../format.dart';
import '../history.dart';
import '../screens/folder_record_screen.dart';
import '../screens/result_detail_screen.dart';
import 'folder_results.dart';
import 'risk_style.dart';

/// Geçmişteki tek kayıt; dokununca sonuç gerekçesiyle açılır.
class HistoryTile extends StatelessWidget {
  const HistoryTile({
    super.key,
    required this.record,
    this.all = const [],
    this.onRemove,
    this.onAsk,
  });

  final HistoryRecord record;

  /// Yüklenmiş bütün kayıtlar; klasörün önceki taraması bunların içinde aranır.
  final List<HistoryRecord> all;

  /// Verilirse satırın sonunda "Kaydı sil" düğmesi gösterilir.
  final VoidCallback? onRemove;

  /// Verilirse açılan sonuçtan sohbet asistanına sorulabilir.
  final void Function(AnalysisResult result)? onAsk;

  @override
  Widget build(BuildContext context) {
    final (level, title, details) = switch (record.entry) {
      final FolderRecord r => _folder(r),
      final DownloadRecord r => (
        r.result?.riskLevel ?? RiskLevel.uncertain,
        r.fileName,
        [
          if (r.result == null) 'İncelenemedi',
          formatDateTime(record.createdAt),
        ],
      ),
      final other => _file(other as AnalysisResult),
    };
    final screen = switch (record.entry) {
      final FolderRecord r => FolderRecordScreen(
        record: r,
        previous: FolderComparison.previousOf(
          r,
          all.map((h) => h.entry).whereType<FolderRecord>(),
        ),
        onAsk: onAsk,
      ),
      final AnalysisResult r => ResultDetailScreen(result: r, onAsk: onAsk),
      DownloadRecord(:final result?) => ResultDetailScreen(
        result: result,
        onAsk: onAsk,
      ),
      _ => null,
    };
    return ListTile(
      contentPadding: EdgeInsets.only(
        left: 16,
        right: onRemove == null ? 16 : 4,
      ),
      title: Text(title, maxLines: 1, overflow: TextOverflow.ellipsis),
      subtitle: Text(details.join(' · ')),
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Tag.risk(context, level),
          if (onRemove != null) ...[
            const SizedBox(width: 4),
            IconButton(
              tooltip: 'Kaydı sil',
              icon: const Icon(Icons.close, size: 18),
              onPressed: onRemove,
            ),
          ],
        ],
      ),
      onTap: screen == null
          ? null
          : () => Navigator.push(
              context,
              MaterialPageRoute<void>(builder: (_) => screen),
            ),
    );
  }
}

(RiskLevel, String, List<String>) _file(AnalysisResult r) => (
  r.riskLevel,
  r.fileName,
  [if (r.analyzedAt case final date?) formatDateTime(date)],
);

/// Klasörün etiketi özet sayfasındaki kararla aynıdır.
(RiskLevel, String, List<String>) _folder(FolderRecord r) => (
  FolderSummary(r).verdict,
  r.name,
  [
    'Klasör',
    '${r.files.length} dosya',
    for (final level in RiskSummary.order)
      if (r.count(level) > 0) '${r.count(level)} ${level.label}',
    if (r.errorCount > 0) '${r.errorCount} taranamadı',
    if (!r.complete) 'yarıda kaldı',
    formatDateTime(r.scannedAt),
  ],
);
