import 'package:flutter/material.dart';

import '../api/client.dart';
import '../api/models.dart';
import '../history.dart';
import 'history_tile.dart';
import 'layout.dart';

/// Ana ekranda sonuç yokken gösterilen son taramalar.
class RecentScans extends StatefulWidget {
  const RecentScans({
    super.key,
    required this.store,
    required this.onShowAll,
    this.onAsk,
  });

  static const _shown = 6;

  final HistoryStore store;
  final VoidCallback onShowAll;
  final void Function(AnalysisResult result)? onAsk;

  @override
  State<RecentScans> createState() => _RecentScansState();
}

class _RecentScansState extends State<RecentScans> {
  List<HistoryRecord>? _records;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    List<HistoryRecord>? records;
    String? error;
    try {
      records = await widget.store.load({HistoryKind.scan, HistoryKind.folder});
    } on ApiException catch (e) {
      error = e.message;
    } catch (_) {
      error = 'Geçmiş okunamadı.';
    }
    if (!mounted) return;
    setState(() {
      _records = records;
      _error = error;
    });
  }

  @override
  Widget build(BuildContext context) {
    final records = _records;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Expanded(
              child: Text(
                'Son taramalar',
                style: Theme.of(context).textTheme.titleMedium,
              ),
            ),
            if (records != null && records.length > RecentScans._shown)
              TextButton(
                onPressed: widget.onShowAll,
                child: const Text('Tümünü gör'),
              ),
          ],
        ),
        const SizedBox(height: 8),
        if (_error case final error?)
          ErrorNote(
            error,
            action: TextButton(
              onPressed: _load,
              child: const Text('Tekrar dene'),
            ),
          )
        else if (records == null)
          const LinearProgressIndicator(minHeight: 2)
        else if (records.isEmpty)
          const Panel(
            child: EmptyNote(
              title: 'Henüz tarama yok',
              text: 'Kontrol ettiğiniz dosya ve klasörler burada listelenir.',
            ),
          )
        else
          PanelList(
            children: [
              for (final r in records.take(RecentScans._shown))
                HistoryTile(record: r, all: records, onAsk: widget.onAsk),
            ],
          ),
      ],
    );
  }
}
