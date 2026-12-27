import 'package:flutter/material.dart';

import '../api/client.dart';
import '../api/models.dart';
import '../format.dart';
import '../quarantine.dart';
import '../widgets/quarantine_button.dart';
import '../widgets/result_view.dart';

/// Tek bir analiz sonucu. [onDetailed] verilirse dosya ayrıntılı olarak yeniden taranabilir.
class ResultDetailScreen extends StatefulWidget {
  const ResultDetailScreen({
    super.key,
    required this.result,
    this.onDetailed,
    this.filePath,
    this.quarantineStore,
  });

  final AnalysisResult result;
  final Future<AnalysisResult> Function()? onDetailed;

  /// Dosyanın yolu biliniyorsa (canlı klasör taraması) karantinaya alınabilir.
  final String? filePath;
  final QuarantineStore? quarantineStore;

  @override
  State<ResultDetailScreen> createState() => _ResultDetailScreenState();
}

class _ResultDetailScreenState extends State<ResultDetailScreen> {
  late AnalysisResult _result = widget.result;
  bool _busy = false;
  bool _quarantined = false;
  String? _error;

  Future<void> _runDetailed() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final r = await widget.onDetailed!();
      if (mounted) setState(() => _result = r);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } catch (_) {
      if (mounted) setState(() => _error = 'Dosya yeniden taranamadı.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget? _quarantineButton() {
    final store = widget.quarantineStore;
    final path = widget.filePath;
    if (store == null || path == null) return null;
    if (!_quarantined && !canQuarantine(_result.riskLevel)) return null;
    return QuarantineButton(
      store: store,
      path: path,
      result: _result,
      enabled: !_busy,
      onQuarantined: () => setState(() => _quarantined = true),
    );
  }

  @override
  Widget build(BuildContext context) {
    final date = _result.analyzedAt;
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Analiz sonucu')),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            if (date != null) ...[
              Text(
                'Analiz zamanı: ${formatDateTime(date)}',
                style: theme.textTheme.bodySmall,
              ),
              const SizedBox(height: 8),
            ],
            ResultView(result: _result, quarantine: _quarantineButton()),
            if (widget.onDetailed != null &&
                !_quarantined &&
                _result.details.isEmpty) ...[
              const SizedBox(height: 16),
              OutlinedButton.icon(
                onPressed: _busy ? null : _runDetailed,
                icon: const Icon(Icons.manage_search),
                label: Text(_busy ? 'Taranıyor…' : 'Ayrıntılı tara'),
              ),
            ],
            if (_error != null)
              Text(_error!, style: TextStyle(color: theme.colorScheme.error)),
          ],
        ),
      ),
    );
  }
}
