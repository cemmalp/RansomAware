import 'package:flutter/material.dart';

import '../api/client.dart';
import '../api/models.dart';
import '../folder_scan.dart';
import '../format.dart';
import '../history.dart';
import '../quarantine.dart';
import '../widgets/folder_results.dart';
import '../widgets/turtle_progress.dart';
import 'result_detail_screen.dart';

/// Seçilen klasörü listeler, onaydan sonra dosyaları tarar ve riske göre sıralar.
class FolderScreen extends StatefulWidget {
  const FolderScreen({
    super.key,
    required this.path,
    required this.createApi,
    required this.historyStore,
    this.quarantineStore,
  });

  final String path;
  final RansomAwareApi Function() createApi;
  final HistoryStore historyStore;

  /// Boşsa karantina düğmesi gösterilmez.
  final QuarantineStore? quarantineStore;

  @override
  State<FolderScreen> createState() => _FolderScreenState();
}

class _FolderScreenState extends State<FolderScreen> {
  FolderListing? _listing;
  FolderScanner? _scanner;

  @override
  void initState() {
    super.initState();
    listFolder(widget.path).then((l) {
      if (mounted) setState(() => _listing = l);
    });
  }

  @override
  void dispose() {
    _scanner?.dispose();
    super.dispose();
  }

  void _start() {
    final scanner = FolderScanner(
      api: widget.createApi(),
      files: _listing!.files,
    );
    setState(() => _scanner = scanner);
    // Ekran kapatılsa bile o ana kadarki sonuçlar geçmişe yazılır.
    scanner.run().then((_) => _remember(scanner));
  }

  Future<void> _remember(FolderScanner scanner) async {
    if (scanner.doneCount == 0) return;
    try {
      await widget.historyStore.addFolder(
        FolderRecord(
          name: folderName(widget.path),
          scannedAt: DateTime.now(),
          total: scanner.files.length,
          files: [
            for (final s in scanner.sorted)
              FolderEntry(
                path: s.file.relativePath,
                level: s.result?.riskLevel,
                error: s.error,
                result: s.result,
              ),
          ],
        ),
      );
    } catch (e) {
      debugPrint('Geçmiş kaydedilemedi: $e');
    }
  }

  Future<AnalysisResult> _detailed(FolderFile file) async {
    final api = widget.createApi();
    try {
      return await api.analyzeFile(
        file.path,
        fileName: file.name,
        mode: AnalysisMode.dual,
      );
    } finally {
      api.close();
    }
  }

  @override
  Widget build(BuildContext context) {
    final listing = _listing;
    final scanner = _scanner;
    return Scaffold(
      appBar: AppBar(title: const Text('Klasör taraması')),
      body: SafeArea(
        child: listing == null
            ? const Center(child: CircularProgressIndicator())
            : scanner == null
            ? _Confirm(path: widget.path, listing: listing, onStart: _start)
            : ListenableBuilder(
                listenable: scanner,
                builder: (context, _) => _Results(
                  scanner: scanner,
                  onOpen: (s) => Navigator.push(
                    context,
                    MaterialPageRoute<void>(
                      builder: (_) => ResultDetailScreen(
                        result: s.result!,
                        onDetailed: () => _detailed(s.file),
                        filePath: s.file.path,
                        quarantineStore: widget.quarantineStore,
                      ),
                    ),
                  ),
                ),
              ),
      ),
    );
  }
}

class _Confirm extends StatelessWidget {
  const _Confirm({
    required this.path,
    required this.listing,
    required this.onStart,
  });

  final String path;
  final FolderListing listing;
  final VoidCallback onStart;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final n = listing.files.length;
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Text(path, style: theme.textTheme.bodySmall),
        const SizedBox(height: 8),
        Text(
          n == 0
              ? 'Bu klasörde taranacak dosya yok'
              : '$n dosya bulundu (${formatSize(listing.totalBytes)})',
          style: theme.textTheme.titleLarge,
        ),
        const SizedBox(height: 8),
        const Text(
          'Dosyalar çalıştırılmadan incelenmek üzere analiz sunucusuna gönderilir; '
          'sunucu kopyaları analizden sonra siler.',
        ),
        if (listing.truncated) ...[
          const SizedBox(height: 8),
          Text(
            'Klasörde daha fazla dosya var; yalnızca ilk $n dosya taranacak.',
          ),
        ],
        if (listing.unreadable > 0) ...[
          const SizedBox(height: 8),
          Text('${listing.unreadable} öğeye erişilemedi, taranmayacak.'),
        ],
        const SizedBox(height: 16),
        FilledButton.icon(
          onPressed: n == 0 ? null : onStart,
          icon: const Icon(Icons.shield_outlined),
          label: const Text('Taramayı başlat'),
        ),
      ],
    );
  }
}

class _Results extends StatelessWidget {
  const _Results({required this.scanner, required this.onOpen});

  final FolderScanner scanner;
  final void Function(ScannedFile file) onOpen;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final total = scanner.files.length;
    final entries = scanner.sorted;
    final title = scanner.running
        ? 'Taranıyor: ${scanner.doneCount} / $total'
        : scanner.fatalError != null || scanner.cancelled
        ? 'Tarama yarıda kaldı: ${scanner.doneCount} / $total'
        : 'Tarama bitti: $total dosya';

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(title, style: theme.textTheme.titleLarge),
                  ),
                  if (scanner.running)
                    TextButton(
                      onPressed: scanner.cancelled ? null : scanner.cancel,
                      child: const Text('Durdur'),
                    ),
                ],
              ),
              const SizedBox(height: 8),
              TurtleProgress(
                value: total == 0 ? 0 : scanner.doneCount / total,
                walking: scanner.running,
              ),
              const SizedBox(height: 12),
              RiskSummary(count: scanner.count, errorCount: scanner.errorCount),
              if (scanner.fatalError != null) ...[
                const SizedBox(height: 12),
                Text(
                  scanner.fatalError!,
                  style: TextStyle(color: theme.colorScheme.error),
                ),
              ],
            ],
          ),
        ),
        const Divider(height: 1),
        Expanded(
          child: ListView.builder(
            itemCount: entries.length,
            itemBuilder: (context, i) {
              final entry = entries[i];
              return FolderFileTile(
                path: entry.file.relativePath,
                level: entry.result?.riskLevel,
                error: entry.error,
                onTap: entry.result == null ? null : () => onOpen(entry),
              );
            },
          ),
        ),
      ],
    );
  }
}
