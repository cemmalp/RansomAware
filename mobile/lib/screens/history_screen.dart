import 'package:flutter/material.dart';

import '../api/models.dart';
import '../format.dart';
import '../history.dart';
import '../widgets/confirm_dialog.dart';
import '../widgets/folder_results.dart';
import '../widgets/risk_style.dart';
import 'folder_record_screen.dart';
import 'result_detail_screen.dart';

/// Önceki analizlerin listesi; bir kayda dokununca sonuç gerekçesiyle açılır.
class HistoryScreen extends StatefulWidget {
  const HistoryScreen({super.key, required this.store});

  final HistoryStore store;

  @override
  State<HistoryScreen> createState() => _HistoryScreenState();
}

class _HistoryScreenState extends State<HistoryScreen> {
  /// [AnalysisResult] veya [FolderRecord]; en yeni üstte.
  List<Object>? _entries;

  @override
  void initState() {
    super.initState();
    _reload();
  }

  Future<void> _reload() async {
    final files = await widget.store.load();
    final folders = await widget.store.loadFolders();
    if (mounted) setState(() => _entries = _merge(files, folders));
  }

  /// İki liste de kendi içinde yeniden eskiye sıralıdır; dosyaların sırası bozulmaz.
  static List<Object> _merge(
    List<AnalysisResult> files,
    List<FolderRecord> folders,
  ) {
    final merged = <Object>[];
    var next = 0;
    for (final file in files) {
      final date = file.analyzedAt;
      while (next < folders.length &&
          (date == null || folders[next].scannedAt.isAfter(date))) {
        merged.add(folders[next++]);
      }
      merged.add(file);
    }
    return merged..addAll(folders.skip(next));
  }

  Future<void> _remove(Object entry) async {
    if (entry is FolderRecord) {
      await widget.store.removeFolder(entry);
    } else {
      await widget.store.remove(entry as AnalysisResult);
    }
    await _reload();
  }

  Future<void> _clear() async {
    final confirmed = await confirm(
      context,
      title: 'Geçmiş silinsin mi?',
      body:
          'Bu cihazdaki tüm analiz kayıtları silinir. Bu işlem geri alınamaz.',
      action: 'Tümünü sil',
    );
    if (!confirmed) return;
    await widget.store.clear();
    await _reload();
  }

  @override
  Widget build(BuildContext context) {
    final entries = _entries;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Geçmiş'),
        actions: [
          if (entries != null && entries.isNotEmpty)
            IconButton(
              tooltip: 'Tümünü sil',
              icon: const Icon(Icons.delete_sweep_outlined),
              onPressed: _clear,
            ),
        ],
      ),
      body: SafeArea(
        child: switch (entries) {
          null => const Center(child: CircularProgressIndicator()),
          [] => const _EmptyHistory(),
          _ => ListView.separated(
            padding: const EdgeInsets.symmetric(vertical: 8),
            itemCount: entries.length,
            separatorBuilder: (_, _) => const Divider(height: 1),
            itemBuilder: (context, i) => _HistoryTile(
              entry: entries[i],
              onOpen: () => Navigator.push(
                context,
                MaterialPageRoute<void>(
                  builder: (_) => switch (entries[i]) {
                    final FolderRecord r => FolderRecordScreen(record: r),
                    final entry => ResultDetailScreen(
                      result: entry as AnalysisResult,
                    ),
                  },
                ),
              ),
              onRemove: () => _remove(entries[i]),
            ),
          ),
        },
      ),
    );
  }
}

class _HistoryTile extends StatelessWidget {
  const _HistoryTile({
    required this.entry,
    required this.onOpen,
    required this.onRemove,
  });

  final Object entry;
  final VoidCallback onOpen;
  final VoidCallback onRemove;

  @override
  Widget build(BuildContext context) {
    final (style, icon, title, details) = switch (entry) {
      final FolderRecord r => _describeFolder(r),
      final other => _describeFile(other as AnalysisResult),
    };
    return ListTile(
      leading: CircleAvatar(
        backgroundColor: style.color,
        child: Icon(icon, color: Colors.white),
      ),
      title: Text(title, maxLines: 1, overflow: TextOverflow.ellipsis),
      subtitle: Text(details.join(' · ')),
      trailing: IconButton(
        tooltip: 'Kaydı sil',
        icon: const Icon(Icons.close),
        onPressed: onRemove,
      ),
      onTap: onOpen,
    );
  }
}

(RiskStyle, IconData, String, List<String>) _describeFile(AnalysisResult r) {
  final style = RiskStyle.of(r.riskLevel);
  final date = r.analyzedAt;
  return (
    style,
    style.icon,
    r.fileName,
    [r.riskLevel.label, if (date != null) formatDateTime(date)],
  );
}

/// Klasörün rengi, içindeki en riskli dosyanın rengidir.
(RiskStyle, IconData, String, List<String>) _describeFolder(FolderRecord r) {
  final levels = [
    for (final level in RiskSummary.order)
      if (r.count(level) > 0) level,
  ];
  // Taranamayan veya yarıda kalan klasör "güvenli" renginde gösterilmez.
  final incomplete = !r.complete || r.errorCount > 0;
  final worst = levels.isEmpty || (incomplete && levels.first == RiskLevel.safe)
      ? RiskLevel.uncertain
      : levels.first;
  return (
    RiskStyle.of(worst),
    Icons.folder_outlined,
    r.name,
    [
      '${r.files.length} dosya',
      for (final level in levels) '${r.count(level)} ${level.label}',
      if (r.errorCount > 0) '${r.errorCount} taranamadı',
      if (!r.complete) 'yarıda kaldı',
      formatDateTime(r.scannedAt),
    ],
  );
}

class _EmptyHistory extends StatelessWidget {
  const _EmptyHistory();

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.history, size: 56, color: theme.hintColor),
            const SizedBox(height: 12),
            Text('Henüz analiz yok', style: theme.textTheme.titleMedium),
            const SizedBox(height: 4),
            const Text(
              'Kontrol ettiğiniz dosyaların sonuçları burada görünür.',
              textAlign: TextAlign.center,
            ),
          ],
        ),
      ),
    );
  }
}
