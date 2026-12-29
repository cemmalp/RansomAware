import 'package:flutter/material.dart';

import '../api/models.dart';
import '../quarantine.dart';
import '../screens/quarantine_screen.dart';
import 'confirm_dialog.dart';

/// "Karantinaya al" düğmesi; onay ister, sonra durumu gösterir.
class QuarantineButton extends StatefulWidget {
  const QuarantineButton({
    super.key,
    required this.store,
    required this.path,
    required this.result,
    this.enabled = true,
    this.onQuarantined,
  });

  final QuarantineStore store;
  final String path;
  final AnalysisResult result;
  final bool enabled;
  final VoidCallback? onQuarantined;

  @override
  State<QuarantineButton> createState() => _QuarantineButtonState();
}

class _QuarantineButtonState extends State<QuarantineButton> {
  bool _busy = false;
  bool _done = false;
  String? _error;

  Future<void> _run() async {
    final confirmed = await confirm(
      context,
      title: 'Karantinaya alınsın mı?',
      body:
          '${widget.path}\n\n'
          'Dosya bu konumdan kaldırılır ve açılamayacak şekilde saklanır. '
          'İsterseniz sonra geri yükleyebilirsiniz.',
      action: 'Karantinaya al',
    );
    if (!confirmed || !mounted) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.store.add(widget.path, widget.result);
      if (!mounted) return;
      setState(() => _done = true);
      widget.onQuarantined?.call();
    } on QuarantineException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } catch (_) {
      if (mounted) setState(() => _error = 'Dosya karantinaya alınamadı.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    if (_done) {
      return Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Flexible(child: Text('Dosya karantinada, artık açılamaz.')),
          const SizedBox(width: 8),
          TextButton(
            onPressed: () => openQuarantine(context, widget.store),
            child: const Text('Karantinayı aç'),
          ),
        ],
      );
    }
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        FilledButton(
          onPressed: _busy || !widget.enabled ? null : _run,
          child: Text(_busy ? 'Karantinaya alınıyor…' : 'Karantinaya al'),
        ),
        if (_error != null) ...[
          const SizedBox(height: 4),
          Text(_error!, style: TextStyle(color: theme.colorScheme.error)),
        ],
      ],
    );
  }
}
