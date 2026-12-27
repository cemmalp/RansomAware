import 'package:flutter/material.dart';

import '../api/models.dart';
import '../file_scan.dart';
import '../format.dart';
import 'turtle_progress.dart';

/// Ana ekranın üst kısmı: dosya/klasör seçimi, tarama modu, ilerleme ve hata.
class FileScanForm extends StatelessWidget {
  const FileScanForm({
    super.key,
    required this.scan,
    required this.ready,
    required this.onPick,
    required this.onScanFolder,
    required this.onAnalyze,
  });

  final FileScanController scan;

  /// Sunucu ayarları yüklendi mi? Yüklenmeden tarama başlatılamaz.
  final bool ready;
  final VoidCallback onPick;
  final VoidCallback onScanFolder;
  final VoidCallback onAnalyze;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final file = scan.file;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          'Şüpheli dosyayı açmadan kontrol edin',
          style: theme.textTheme.titleLarge,
        ),
        const SizedBox(height: 4),
        Text(
          'Dosya cihazınızda açılmaz veya çalıştırılmaz; incelenmek üzere '
          'analiz sunucusuna gönderilir.',
          style: theme.textTheme.bodyMedium,
        ),
        const SizedBox(height: 16),
        Wrap(
          spacing: 12,
          runSpacing: 8,
          children: [
            OutlinedButton.icon(
              onPressed: scan.busy ? null : onPick,
              icon: const Icon(Icons.attach_file),
              label: Text(file == null ? 'Dosya seç' : 'Başka dosya seç'),
            ),
            OutlinedButton.icon(
              onPressed: scan.busy || !ready ? null : onScanFolder,
              icon: const Icon(Icons.folder_open),
              label: const Text('Klasör tara'),
            ),
          ],
        ),
        if (file != null)
          ListTile(
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.insert_drive_file_outlined),
            title: Text(file.name, overflow: TextOverflow.ellipsis),
            subtitle: Text(formatSize(file.size)),
          ),
        const SizedBox(height: 8),
        SegmentedButton<AnalysisMode>(
          segments: [
            for (final m in AnalysisMode.values)
              ButtonSegment(value: m, label: Text(m.label)),
          ],
          selected: {scan.mode},
          onSelectionChanged: scan.busy ? null : (s) => scan.setMode(s.first),
        ),
        const SizedBox(height: 4),
        Text(scan.mode.description, style: theme.textTheme.bodySmall),
        const SizedBox(height: 16),
        FilledButton.icon(
          onPressed: file == null || scan.busy || !ready ? null : onAnalyze,
          icon: const Icon(Icons.shield_outlined),
          label: const Text('Kontrol et'),
        ),
        if (scan.busy) ...[
          const SizedBox(height: 16),
          Text(
            scan.mode == AnalysisMode.dual
                ? 'Ayrıntılı inceleniyor… Yapay zekâ ajanları açıksa birkaç dakika sürebilir.'
                : 'Analiz ediliyor…',
          ),
          const SizedBox(height: 8),
          const TurtleProgress(),
        ],
        if (scan.error != null) ...[
          const SizedBox(height: 16),
          Card(
            color: theme.colorScheme.errorContainer,
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Text(
                scan.error!,
                style: TextStyle(color: theme.colorScheme.onErrorContainer),
              ),
            ),
          ),
        ],
      ],
    );
  }
}
