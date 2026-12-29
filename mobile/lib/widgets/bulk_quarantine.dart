import 'package:flutter/material.dart';

import '../api/models.dart';
import '../folder_scan.dart';
import '../quarantine.dart';
import '../screens/quarantine_screen.dart';
import 'confirm_dialog.dart';

/// Klasördeki riskli dosyaların hepsini tek onayla karantinaya alır.
///
/// Bir dosya alınamazsa diğerleri yine alınır; alınamayanlar nedeniyle birlikte gösterilir.
class BulkQuarantine extends StatefulWidget {
  const BulkQuarantine({
    super.key,
    required this.store,
    required this.files,
    required this.quarantined,
    required this.onQuarantined,
    required this.onReturn,
  });

  final QuarantineStore store;

  /// Henüz karantinaya alınmamış riskli dosyalar.
  final List<ScannedFile> files;

  /// Bu taramada karantinaya alınmış dosya sayısı.
  final int quarantined;
  final void Function(ScannedFile file) onQuarantined;

  /// Karantina ekranından dönülünce çağrılır.
  final VoidCallback onReturn;

  @override
  State<BulkQuarantine> createState() => _BulkQuarantineState();
}

class _BulkQuarantineState extends State<BulkQuarantine> {
  static const _maxListed = 6;

  /// İşlem sürerken "2 / 5" gibi.
  String? _progress;
  List<(ScannedFile, String)> _failed = [];

  Future<void> _run() async {
    // Dosyalar taşındıkça widget.files kısalır; onaylanan liste değişmemeli.
    final files = [...widget.files];
    if (!await _confirm(files) || !mounted) return;
    final failed = <(ScannedFile, String)>[];
    for (final (i, s) in files.indexed) {
      if (mounted) setState(() => _progress = '${i + 1} / ${files.length}');
      try {
        await widget.store.add(s.file.path, s.result!);
        widget.onQuarantined(s);
      } on QuarantineException catch (e) {
        failed.add((s, e.message));
      } catch (_) {
        failed.add((s, 'Dosya karantinaya alınamadı.'));
      }
    }
    if (!mounted) return;
    setState(() {
      _progress = null;
      _failed = failed;
    });
  }

  Future<bool> _confirm(List<ScannedFile> files) {
    int count(RiskLevel l) =>
        files.where((s) => s.result!.riskLevel == l).length;
    final counts = [
      for (final level in [RiskLevel.highRisk, RiskLevel.suspicious])
        if (count(level) > 0) '${count(level)} ${level.label}',
    ].join(', ');
    return confirm(
      context,
      title: '${files.length} dosya karantinaya alınsın mı?',
      body: [
        '$counts:',
        for (final s in files.take(_maxListed)) '• ${s.file.relativePath}',
        if (files.length > _maxListed)
          've ${files.length - _maxListed} dosya daha',
        '',
        'Dosyalar klasörden kaldırılır ve açılamayacak şekilde saklanır. '
            'İsterseniz sonra geri yükleyebilirsiniz.',
      ].join('\n'),
      action: 'Hepsini karantinaya al',
    );
  }

  Future<void> _openQuarantine() async {
    await openQuarantine(context, widget.store);
    widget.onReturn();
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final n = widget.files.length;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (widget.quarantined > 0)
          Wrap(
            crossAxisAlignment: WrapCrossAlignment.center,
            spacing: 8,
            children: [
              Text(
                '${widget.quarantined} dosya karantinada, artık açılamaz. '
                'Sonuç kalan dosyalara göre güncellendi.',
              ),
              TextButton(
                onPressed: _progress == null ? _openQuarantine : null,
                child: const Text('Karantinayı aç'),
              ),
            ],
          ),
        if (_progress case final progress?)
          FilledButton(
            onPressed: null,
            child: Text('Karantinaya alınıyor: $progress'),
          )
        else if (n > 0)
          FilledButton(
            onPressed: _run,
            child: Text(
              n == 1
                  ? 'Riskli dosyayı karantinaya al'
                  : '$n riskli dosyayı karantinaya al',
            ),
          ),
        for (final (s, message) in _failed)
          if (widget.files.contains(s))
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(
                '${s.file.relativePath}: $message',
                style: TextStyle(color: theme.colorScheme.error),
              ),
            ),
      ],
    );
  }
}
