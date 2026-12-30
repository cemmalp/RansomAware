import 'package:flutter/material.dart';

import '../api/models.dart';
import '../history.dart';
import '../widgets/folder_results.dart';
import '../widgets/folder_summary_view.dart';
import '../widgets/layout.dart';
import 'result_detail_screen.dart';

/// Geçmişteki bir klasör taramasının dosyaları.
class FolderRecordScreen extends StatelessWidget {
  const FolderRecordScreen({
    super.key,
    required this.record,
    this.previous,
    this.onAsk,
  });

  final FolderRecord record;

  /// Aynı klasörün bundan önceki taraması (varsa).
  final FolderRecord? previous;
  final void Function(AnalysisResult result)? onAsk;

  void _open(BuildContext context, FolderEntry f) => Navigator.push(
    context,
    MaterialPageRoute<void>(
      builder: (_) => ResultDetailScreen(result: f.result!, onAsk: onAsk),
    ),
  );

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(record.name)),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            PageWidth(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  FolderSummaryView(
                    record: record,
                    previous: previous,
                    onOpen: (f) => _open(context, f),
                  ),
                  const SizedBox(height: 24),
                  Text(
                    'Bütün dosyalar',
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                  const SizedBox(height: 8),
                  if (record.files.isNotEmpty)
                    PanelList(
                      children: [
                        for (final f in record.files)
                          FolderFileTile(
                            path: f.path,
                            level: f.level,
                            error: f.error,
                            onTap: f.result == null
                                ? null
                                : () => _open(context, f),
                          ),
                      ],
                    ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
