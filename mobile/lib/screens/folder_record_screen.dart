import 'package:flutter/material.dart';

import '../format.dart';
import '../history.dart';
import '../widgets/folder_results.dart';
import 'result_detail_screen.dart';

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
