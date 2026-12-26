import 'package:flutter/material.dart';

import '../api/client.dart';
import '../api/models.dart';
import '../format.dart';
import '../history.dart';
import '../quarantine.dart';
import '../widgets/folder_results.dart';
import '../widgets/quarantine_button.dart';
import '../widgets/result_view.dart';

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
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Geçmiş silinsin mi?'),
        content: const Text(
          'Bu cihazdaki tüm analiz kayıtları silinir. Bu işlem geri alınamaz.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Vazgeç'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Tümünü sil'),
          ),
        ],
      ),
    );
    if (confirmed != true) return;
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

/// Geçmişteki bir klasör taramasının dosyaları.
class FolderRecordScreen extends StatelessWidget {
  const FolderRecordScreen({super.key, required this.record});

  final FolderRecord record;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: Text(record.name)),
      body: SafeArea(
        child: ListView.builder(
          itemCount: record.files.length + 1,
          itemBuilder: (context, i) {
            if (i == 0) {
              return Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Tarama zamanı: ${formatDateTime(record.scannedAt)}',
                      style: theme.textTheme.bodySmall,
                    ),
                    const SizedBox(height: 4),
                    Text(
                      record.complete
                          ? '${record.total} dosya tarandı'
                          : 'Tarama yarıda kaldı: ${record.files.length} / ${record.total}',
                      style: theme.textTheme.titleLarge,
                    ),
                    const SizedBox(height: 12),
                    RiskSummary(
                      count: record.count,
                      errorCount: record.errorCount,
                    ),
                  ],
                ),
              );
            }
            final file = record.files[i - 1];
            final result = file.result;
            return FolderFileTile(
              path: file.path,
              level: file.level,
              error: file.error,
              onTap: result == null
                  ? null
                  : () => Navigator.push(
                      context,
                      MaterialPageRoute<void>(
                        builder: (_) => ResultDetailScreen(result: result),
                      ),
                    ),
            );
          },
        ),
      ),
    );
  }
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

/// Tek bir analiz sonucu. [onDetailed] verilirse dosya ayrıntılı olarak yeniden taranabilir.
class ResultDetailScreen extends StatefulWidget {
  const ResultDetailScreen({
    super.key,
    required this.result,
    this.onDetailed,
    this.filePath,
    this.quarantineStore,
  });

  final AnalysisResult result;
  final Future<AnalysisResult> Function()? onDetailed;

  /// Dosyanın yolu biliniyorsa (canlı klasör taraması) karantinaya alınabilir.
  final String? filePath;
  final QuarantineStore? quarantineStore;

  @override
  State<ResultDetailScreen> createState() => _ResultDetailScreenState();
}

class _ResultDetailScreenState extends State<ResultDetailScreen> {
  late AnalysisResult _result = widget.result;
  bool _busy = false;
  bool _quarantined = false;
  String? _error;

  Future<void> _runDetailed() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final r = await widget.onDetailed!();
      if (mounted) setState(() => _result = r);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } catch (_) {
      if (mounted) setState(() => _error = 'Dosya yeniden taranamadı.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget? _quarantineButton() {
    final store = widget.quarantineStore;
    final path = widget.filePath;
    if (store == null || path == null) return null;
    if (!_quarantined && !canQuarantine(_result.riskLevel)) return null;
    return QuarantineButton(
      store: store,
      path: path,
      result: _result,
      enabled: !_busy,
      onQuarantined: () => setState(() => _quarantined = true),
    );
  }

  @override
  Widget build(BuildContext context) {
    final date = _result.analyzedAt;
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Analiz sonucu')),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            if (date != null) ...[
              Text(
                'Analiz zamanı: ${formatDateTime(date)}',
                style: theme.textTheme.bodySmall,
              ),
              const SizedBox(height: 8),
            ],
            ResultView(result: _result, quarantine: _quarantineButton()),
            if (widget.onDetailed != null &&
                !_quarantined &&
                _result.details.isEmpty) ...[
              const SizedBox(height: 16),
              OutlinedButton.icon(
                onPressed: _busy ? null : _runDetailed,
                icon: const Icon(Icons.manage_search),
                label: Text(_busy ? 'Taranıyor…' : 'Ayrıntılı tara'),
              ),
            ],
            if (_error != null)
              Text(_error!, style: TextStyle(color: theme.colorScheme.error)),
          ],
        ),
      ),
    );
  }
}
