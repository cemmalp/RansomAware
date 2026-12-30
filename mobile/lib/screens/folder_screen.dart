import 'dart:io';

import 'package:flutter/material.dart';

import '../api/client.dart';
import '../api/models.dart';
import '../folder_comparison.dart';
import '../folder_scan.dart';
import '../folder_source.dart';
import '../format.dart';
import '../history.dart';
import '../quarantine.dart';
import '../widgets/bulk_quarantine.dart';
import '../widgets/folder_results.dart';
import '../widgets/folder_summary_view.dart';
import '../widgets/layout.dart';
import '../widgets/scan_terminal.dart';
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
    this.onAsk,
  });

  final String path;
  final RansomAwareApi Function() createApi;
  final HistoryStore historyStore;

  /// Boşsa karantina düğmesi gösterilmez.
  final QuarantineStore? quarantineStore;
  final void Function(AnalysisResult result)? onAsk;

  @override
  State<FolderScreen> createState() => _FolderScreenState();
}

class _FolderScreenState extends State<FolderScreen> {
  late final _source = FolderSource.of(widget.path);
  FolderListing? _listing;
  FolderScanner? _scanner;

  /// Tarama bitince dolar; ekran özete geçer.
  FolderRecord? _record;
  bool _showFiles = false;

  /// Aynı klasörün önceki taraması. [_historyRead] olmadan "ilk tarama" denmez.
  FolderRecord? _previous;
  bool _historyRead = false;

  /// Bu ekrandan karantinaya alınan dosyaların klasör içindeki yolları.
  Set<String> _quarantined = {};

  @override
  void initState() {
    super.initState();
    _source.list(widget.path).then((l) {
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
      source: _source,
    );
    setState(() => _scanner = scanner);
    final clock = Stopwatch()..start();
    scanner.run().then((_) {
      if (scanner.doneCount == 0) return;
      final record = _toRecord(scanner, clock.elapsed);
      // Sunucu bağlantısı koptuysa hata mesajının göründüğü liste açık kalır.
      if (mounted && scanner.fatalError == null) {
        setState(() => _record = record);
        _findPrevious(record);
      }
      // Ekran kapatılsa bile o ana kadarki sonuçlar geçmişe yazılır.
      _remember(record);
    });
  }

  FolderRecord _toRecord(FolderScanner scanner, Duration duration) =>
      FolderRecord(
        name: folderName(widget.path),
        folderId: folderIdOf(widget.path),
        scannedAt: DateTime.now(),
        total: scanner.files.length,
        duration: duration,
        truncated: _listing!.truncated,
        unreadable: _listing!.unreadable,
        files: [
          for (final s in scanner.sorted)
            FolderEntry(
              path: s.file.relativePath,
              level: s.result?.riskLevel,
              error: s.error,
              result: s.result,
            ),
        ],
      );

  Future<void> _open(ScannedFile s) async {
    // Karantinadaki dosya yerinde değildir; yeniden taranamaz veya taşınamaz.
    final gone = _quarantined.contains(s.file.relativePath);
    await Navigator.push(
      context,
      MaterialPageRoute<void>(
        builder: (_) => ResultDetailScreen(
          result: s.result!,
          onDetailed: gone ? null : () => _detailed(s.file),
          filePath: gone ? null : s.file.path,
          quarantineStore: widget.quarantineStore,
          onQuarantined: () => _markQuarantined(s.file),
          onAsk: widget.onAsk,
        ),
      ),
    );
    await _forgetRestored();
  }

  void _markQuarantined(FolderFile file) {
    if (mounted) {
      setState(() => _quarantined = {..._quarantined, file.relativePath});
    }
  }

  /// Karantina ekranında geri yüklenen dosyalar yeniden riskli sayılır.
  Future<void> _forgetRestored() async {
    final back = {
      for (final s in _scanner!.sorted)
        if (_quarantined.contains(s.file.relativePath) &&
            await File(s.file.path).exists())
          s.file.relativePath,
    };
    if (back.isNotEmpty && mounted) {
      setState(() => _quarantined = _quarantined.difference(back));
    }
  }

  Future<void> _findPrevious(FolderRecord record) async {
    try {
      final history = await widget.historyStore.load({HistoryKind.folder});
      if (!mounted) return;
      setState(() {
        _historyRead = true;
        _previous = FolderComparison.previousOf(
          record,
          history.map((h) => h.entry).whereType<FolderRecord>(),
        );
      });
    } catch (e) {
      debugPrint('Önceki tarama okunamadı: $e');
    }
  }

  Widget? _quarantineSection(FolderScanner scanner) {
    final store = widget.quarantineStore;
    if (store == null) return null;
    final files = [
      for (final s in scanner.sorted)
        if (s.result case final result? when result.riskLevel.risky)
          if (!_quarantined.contains(s.file.relativePath)) s,
    ];
    if (files.isEmpty && _quarantined.isEmpty) return null;
    return BulkQuarantine(
      store: store,
      files: files,
      quarantined: _quarantined.length,
      onQuarantined: (s) => _markQuarantined(s.file),
      onReturn: _forgetRestored,
    );
  }

  Future<void> _remember(FolderRecord record) async {
    try {
      await widget.historyStore.addFolder(record);
    } catch (e) {
      debugPrint('Geçmiş kaydedilemedi: $e');
    }
  }

  Future<AnalysisResult> _detailed(FolderFile file) async {
    final api = widget.createApi();
    try {
      return await _source.read(
        file,
        (path) =>
            api.analyzeFile(path, fileName: file.name, mode: AnalysisMode.dual),
      );
    } finally {
      api.close();
    }
  }

  @override
  Widget build(BuildContext context) {
    final listing = _listing;
    final scanner = _scanner;
    final record = _record;
    final summary = record != null && !_showFiles;
    return Scaffold(
      appBar: AppBar(
        title: Text(summary ? 'Tarama özeti' : 'Klasör taraması'),
        actions: [
          if (record != null && _showFiles)
            Padding(
              padding: const EdgeInsets.only(right: 12),
              child: TextButton(
                onPressed: () => setState(() => _showFiles = false),
                child: const Text('Özete dön'),
              ),
            ),
        ],
      ),
      body: SafeArea(
        child: listing == null
            ? const Center(child: CircularProgressIndicator())
            : scanner == null
            ? _Confirm(path: widget.path, listing: listing, onStart: _start)
            : summary
            ? SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: PageWidth(
                  child: FolderSummaryView(
                    record: record,
                    previous: _previous,
                    firstScan: _historyRead && _previous == null,
                    quarantined: _quarantined,
                    quarantine: _quarantineSection(scanner),
                    onOpen: (entry) => _open(
                      scanner.sorted.firstWhere(
                        (s) => s.file.relativePath == entry.path,
                      ),
                    ),
                    action: OutlinedButton(
                      onPressed: () => setState(() => _showFiles = true),
                      child: const Text('Bütün dosyaları göster'),
                    ),
                  ),
                ),
              )
            : ListenableBuilder(
                listenable: scanner,
                builder: (context, _) => _Results(
                  scanner: scanner,
                  quarantined: _quarantined,
                  onOpen: _open,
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
    return SingleChildScrollView(
      padding: const EdgeInsets.all(16),
      child: PageWidth(
        maxWidth: 640,
        child: Panel(
          padding: const EdgeInsets.all(20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                n == 0
                    ? 'Bu klasörde taranacak dosya yok'
                    : '$n dosya bulundu (${formatSize(listing.totalBytes)})',
                style: theme.textTheme.titleLarge,
              ),
              const SizedBox(height: 2),
              Text(path, style: theme.textTheme.bodySmall),
              const SizedBox(height: 16),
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
              const SizedBox(height: 20),
              Align(
                alignment: Alignment.centerLeft,
                child: FilledButton(
                  onPressed: n == 0 ? null : onStart,
                  child: const Text('Taramayı başlat'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _Results extends StatelessWidget {
  const _Results({
    required this.scanner,
    required this.quarantined,
    required this.onOpen,
  });

  final FolderScanner scanner;
  final Set<String> quarantined;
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

    return PageWidth(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 16, 16, 0),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Expanded(child: Text(title, style: theme.textTheme.titleLarge)),
                if (scanner.running)
                  OutlinedButton(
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
            // Alçak pencerede yer sonuç listesine kalır.
            if (scanner.running &&
                MediaQuery.sizeOf(context).height >= 600) ...[
              const SizedBox(height: 12),
              ScanTerminal(
                steps: const ['Dosyaların içi okunuyor'],
                path: scanner.reading?.path,
                name: scanner.reading?.name,
              ),
            ],
            const SizedBox(height: 16),
            RiskSummary(count: scanner.count, errorCount: scanner.errorCount),
            if (scanner.fatalError != null) ...[
              const SizedBox(height: 16),
              ErrorNote(scanner.fatalError!),
            ],
            const SizedBox(height: 16),
            if (entries.isNotEmpty)
              Expanded(
                child: Panel(
                  child: ListView.separated(
                    itemCount: entries.length,
                    separatorBuilder: (_, _) => const Divider(),
                    itemBuilder: (context, i) {
                      final entry = entries[i];
                      return FolderFileTile(
                        path: entry.file.relativePath,
                        level: entry.result?.riskLevel,
                        error: entry.error,
                        quarantined: quarantined.contains(
                          entry.file.relativePath,
                        ),
                        onTap: entry.result == null
                            ? null
                            : () => onOpen(entry),
                      );
                    },
                  ),
                ),
              ),
            const SizedBox(height: 16),
          ],
        ),
      ),
    );
  }
}
