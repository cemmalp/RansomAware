import 'package:flutter/material.dart';

import '../api/models.dart';
import '../quarantine.dart';
import '../screens/quarantine_screen.dart';

/// Karantina yalnızca riskli sonuçlarda önerilir.
bool canQuarantine(RiskLevel level) =>
    level == RiskLevel.highRisk || level == RiskLevel.suspicious;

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
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Karantinaya alınsın mı?'),
        content: Text(
          '${widget.path}\n\n'
          'Dosya bu konumdan kaldırılır ve açılamayacak şekilde saklanır. '
          'İsterseniz sonra geri yükleyebilirsiniz.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Vazgeç'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Karantinaya al'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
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
      return Card(
        margin: EdgeInsets.zero,
        child: ListTile(
          leading: const Icon(Icons.inventory_2_outlined),
          title: const Text('Dosya karantinada'),
          subtitle: const Text('Artık açılamaz.'),
          trailing: TextButton(
            onPressed: () => openQuarantine(context, widget.store),
            child: const Text('Karantinayı aç'),
          ),
        ),
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        FilledButton.icon(
          onPressed: _busy || !widget.enabled ? null : _run,
          icon: const Icon(Icons.inventory_2_outlined),
          label: Text(_busy ? 'Karantinaya alınıyor…' : 'Karantinaya al'),
        ),
        if (_error != null) ...[
          const SizedBox(height: 4),
          Text(_error!, style: TextStyle(color: theme.colorScheme.error)),
        ],
      ],
    );
  }
}
