import 'package:flutter/material.dart';

import '../api/models.dart';
import '../file_scan.dart';
import '../format.dart';
import 'layout.dart';
import 'mode_picker.dart';
import 'scan_terminal.dart';
import 'turtle_progress.dart';

/// Kontrol paneli: dosya/klasör seçimi, tarama modu, ilerleme ve hata.
class FileScanForm extends StatelessWidget {
  const FileScanForm({
    super.key,
    required this.scan,
    required this.onPick,
    required this.onScanFolder,
    required this.onCheckLink,
    required this.onAnalyze,
  });

  final FileScanController scan;
  final VoidCallback onPick;
  final VoidCallback onScanFolder;
  final VoidCallback onCheckLink;
  final VoidCallback onAnalyze;

  @override
  Widget build(BuildContext context) {
    final type = Theme.of(context).textTheme;
    final file = scan.file;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text('Şüpheli dosyayı açmadan kontrol edin', style: type.titleLarge),
        const SizedBox(height: 6),
        Text(
          'Dosya cihazınızda açılmaz veya çalıştırılmaz; incelenmek üzere '
          'analiz sunucusuna gönderilir.',
          style: type.bodySmall,
        ),
        const SizedBox(height: 24),
        Text('Dosya', style: type.titleSmall),
        const SizedBox(height: 8),
        Panel(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
          child: Row(
            children: [
              Expanded(
                child: Text(
                  file?.name ?? 'Dosya seçilmedi',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: file == null
                      ? type.bodySmall
                      : type.bodyMedium?.copyWith(fontWeight: FontWeight.w500),
                ),
              ),
              if (file != null) ...[
                const SizedBox(width: 12),
                Text(formatSize(file.size), style: type.bodySmall),
              ],
            ],
          ),
        ),
        const SizedBox(height: 8),
        Row(
          children: [
            Expanded(
              child: OutlinedButton(
                onPressed: scan.busy ? null : onPick,
                child: Text(file == null ? 'Dosya seç' : 'Değiştir'),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: OutlinedButton(
                onPressed: scan.busy ? null : onScanFolder,
                child: const Text('Klasör tara'),
              ),
            ),
          ],
        ),
        const SizedBox(height: 8),
        OutlinedButton(
          onPressed: scan.busy ? null : onCheckLink,
          child: const Text('Linki kontrol et'),
        ),
        const SizedBox(height: 24),
        ModePicker(
          mode: scan.mode,
          enabled: !scan.busy,
          onChanged: scan.setMode,
        ),
        const SizedBox(height: 16),
        FilledButton(
          onPressed: file == null || scan.busy ? null : onAnalyze,
          child: const Text('Kontrol et'),
        ),
        if (scan.busy) ...[
          const SizedBox(height: 24),
          Text(
            scan.mode == AnalysisMode.dual
                ? 'Ayrıntılı inceleniyor… Yapay zekâ ajanları açıksa birkaç dakika sürebilir.'
                : 'Analiz ediliyor…',
            style: type.bodySmall,
          ),
          const SizedBox(height: 8),
          const TurtleProgress(),
          const SizedBox(height: 12),
          ScanTerminal(
            steps: [
              'Dosya okunuyor',
              'Şüpheli izler aranıyor',
              'Model ve kurallar değerlendiriyor',
              if (scan.mode == AnalysisMode.dual)
                'Yapay zekâ ajanları inceliyor',
            ],
            path: file?.path,
            name: file?.name,
          ),
        ],
        if (scan.error != null) ...[
          const SizedBox(height: 16),
          ErrorNote(scan.error!),
        ],
      ],
    );
  }
}
