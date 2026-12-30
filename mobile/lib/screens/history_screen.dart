import 'dart:async';

import 'package:flutter/material.dart';

import '../api/client.dart';
import '../api/models.dart';
import '../history.dart';
import '../widgets/confirm_dialog.dart';
import '../widgets/history_tile.dart';
import '../widgets/layout.dart';

/// Hesabın geçmişi; bir kayda dokununca sonuç gerekçesiyle açılır.
class HistoryScreen extends StatefulWidget {
  const HistoryScreen({super.key, required this.store, this.onAsk})
    : kinds = const {HistoryKind.scan, HistoryKind.folder},
      title = 'Geçmiş',
      emptyTitle = 'Henüz analiz yok',
      emptyText = 'Kontrol ettiğiniz dosyaların sonuçları burada görünür.',
      refreshEvery = null;

  /// Auto Watch açıkken yeni inen dosyalar listeye kendiliğinden eklenir.
  const HistoryScreen.downloads({super.key, required this.store, this.onAsk})
    : kinds = const {HistoryKind.download},
      title = 'İndirme geçmişi',
      emptyTitle = 'Henüz indirme kontrolü yok',
      emptyText =
          'Auto Watch açıkken inen dosyaların sonuçları burada görünür.',
      refreshEvery = const Duration(seconds: 4);

  final HistoryStore store;
  final void Function(AnalysisResult result)? onAsk;
  final Set<HistoryKind> kinds;
  final String title;
  final String emptyTitle;
  final String emptyText;
  final Duration? refreshEvery;

  @override
  State<HistoryScreen> createState() => _HistoryScreenState();
}

class _HistoryScreenState extends State<HistoryScreen> {
  List<HistoryRecord>? _records;
  String? _error;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _reload();
    final every = widget.refreshEvery;
    if (every != null) _timer = Timer.periodic(every, (_) => _reload());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _reload() => _run(() async {});

  /// [change] uygulanır, sonra liste sunucudan yeniden okunur.
  Future<void> _run(Future<void> Function() change) async {
    List<HistoryRecord>? records;
    String? error;
    try {
      await change();
      records = await widget.store.load(widget.kinds);
    } on ApiException catch (e) {
      error = e.message;
    } catch (_) {
      error = 'Geçmiş okunamadı.';
    }
    if (!mounted) return;
    setState(() {
      _records = records ?? _records;
      _error = error;
    });
  }

  Future<void> _clear() async {
    final confirmed = await confirm(
      context,
      title: '${widget.title} silinsin mi?',
      body: 'Hesabınızdaki bu kayıtların tümü silinir. Bu işlem geri alınamaz.',
      action: 'Tümünü sil',
    );
    if (confirmed) await _run(() => widget.store.clear(widget.kinds));
  }

  @override
  Widget build(BuildContext context) {
    final records = _records;
    final error = _error;
    return Scaffold(
      appBar: AppBar(
        title: Text(widget.title),
        actions: [
          if (records != null && records.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(right: 12),
              child: TextButton(
                onPressed: _clear,
                child: const Text('Tümünü sil'),
              ),
            ),
        ],
      ),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            PageWidth(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (error != null) ...[
                    ErrorNote(
                      error,
                      action: TextButton(
                        onPressed: _reload,
                        child: const Text('Tekrar dene'),
                      ),
                    ),
                    const SizedBox(height: 16),
                  ],
                  switch (records) {
                    null when error != null => const SizedBox(),
                    null => const LinearProgressIndicator(minHeight: 2),
                    [] => Panel(
                      child: EmptyNote(
                        title: widget.emptyTitle,
                        text: widget.emptyText,
                      ),
                    ),
                    _ => PanelList(
                      children: [
                        for (final r in records)
                          HistoryTile(
                            record: r,
                            all: records,
                            onRemove: () => _run(() => widget.store.remove(r)),
                            onAsk: widget.onAsk,
                          ),
                      ],
                    ),
                  },
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
