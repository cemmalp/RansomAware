import 'package:flutter/material.dart';

import '../api/client.dart';
import '../api/models.dart';
import '../format.dart';
import '../quarantine.dart';
import '../widgets/layout.dart';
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
    this.onQuarantined,
    this.onAsk,
  });

  final AnalysisResult result;
  final Future<AnalysisResult> Function()? onDetailed;

  /// Dosyanın yolu biliniyorsa (canlı klasör taraması) karantinaya alınabilir.
  final String? filePath;
  final QuarantineStore? quarantineStore;
  final VoidCallback? onQuarantined;

  /// Verilirse dosya sohbet asistanına sorulabilir.
  final void Function(AnalysisResult result)? onAsk;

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
    if (!_quarantined && !_result.riskLevel.risky) return null;
    return QuarantineButton(
      store: store,
      path: path,
      result: _result,
      enabled: !_busy,
      onQuarantined: () {
        setState(() => _quarantined = true);
        widget.onQuarantined?.call();
      },
      onRestored: () => setState(() => _quarantined = false),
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
            PageWidth(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (date != null) ...[
                    Text(
                      'Analiz zamanı: ${formatDateTime(date)}',
                      style: theme.textTheme.bodySmall,
                    ),
                    const SizedBox(height: 8),
                  ],
                  ResultView(
                    result: _result,
                    onAsk: switch (widget.onAsk) {
                      final ask? => () => ask(_result),
                      null => null,
                    },
                    quarantine: _quarantineButton(),
                  ),
                  if (_error != null) ...[
                    const SizedBox(height: 16),
                    ErrorNote(_error!),
                  ],
                  if (widget.onDetailed != null &&
                      !_quarantined &&
                      _result.details.isEmpty) ...[
                    const SizedBox(height: 16),
                    Align(
                      alignment: Alignment.centerLeft,
                      child: OutlinedButton(
                        onPressed: _busy ? null : _runDetailed,
                        child: Text(_busy ? 'Taranıyor…' : 'Ayrıntılı tara'),
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
