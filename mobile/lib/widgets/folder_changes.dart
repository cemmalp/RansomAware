import 'package:flutter/material.dart';

import '../folder_comparison.dart';
import '../format.dart';
import '../history.dart';
import 'layout.dart';

/// Klasörün önceki taramadan beri nasıl değiştiği; satıra dokununca dosyalar listelenir.
class FolderChanges extends StatelessWidget {
  const FolderChanges(this.comparison, {super.key});

  final FolderComparison comparison;

  static const _maxFiles = 20;

  @override
  Widget build(BuildContext context) {
    final c = comparison;
    final type = Theme.of(context).textTheme;
    final groups = [
      ('Yeni risk', c.newRisks),
      ('Yeni dosya', c.added),
      ('Giderilen risk', c.resolved),
      ('Artık olmayan dosya', c.removed),
    ].where((g) => g.$2.isNotEmpty);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text('Önceki taramadan beri', style: type.titleMedium),
        const SizedBox(height: 8),
        PanelList(
          children: [
            Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(c.title, style: type.titleMedium),
                  const SizedBox(height: 2),
                  Text(
                    'Önceki tarama: ${formatDateTime(c.previous.scannedAt)}',
                    style: type.bodySmall,
                  ),
                  if (c.onlyShared) ...[
                    const SizedBox(height: 8),
                    Text(
                      'Klasörde tek taramaya sığmayacak kadar dosya var; yalnızca iki '
                      'taramada da bulunan dosyalar karşılaştırıldı.',
                      style: type.bodySmall,
                    ),
                  ],
                ],
              ),
            ),
            for (final (label, files) in groups) _group(label, files, type),
          ],
        ),
      ],
    );
  }

  Widget _group(String label, List<FolderEntry> files, TextTheme type) =>
      ExpansionTile(
        title: Text('$label (${files.length})'),
        shape: const Border(),
        collapsedShape: const Border(),
        tilePadding: const EdgeInsets.symmetric(horizontal: 16),
        childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
        expandedAlignment: Alignment.centerLeft,
        expandedCrossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (final f in files.take(_maxFiles))
            Padding(
              padding: const EdgeInsets.only(bottom: 4),
              child: Text(f.path, style: type.bodySmall),
            ),
          if (files.length > _maxFiles)
            Text('ve ${files.length - _maxFiles} dosya daha'),
        ],
      );
}
