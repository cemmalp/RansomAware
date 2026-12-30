import 'dart:io';

import 'package:flutter/material.dart';

import '../api/models.dart';
import '../quarantine.dart';
import '../screens/quarantine_screen.dart';
import 'confirm_dialog.dart';

enum _Status { inPlace, quarantined, deleted }

/// "Karantinaya al" düğmesi; onay ister, sonra durumu gösterir.
///
/// Dosya karantinadan geri yüklenirse düğme yeniden "Karantinaya al" olur.
class QuarantineButton extends StatefulWidget {
  const QuarantineButton({
    super.key,
    required this.store,
    required this.path,
    required this.result,
    this.enabled = true,
    this.onQuarantined,
    this.onRestored,
  });

  final QuarantineStore store;
  final String path;
  final AnalysisResult result;
  final bool enabled;
  final VoidCallback? onQuarantined;
  final VoidCallback? onRestored;

  @override
  State<QuarantineButton> createState() => _QuarantineButtonState();
}

class _QuarantineButtonState extends State<QuarantineButton> {
  bool _busy = false;
  _Status _status = _Status.inPlace;

  /// Bu düğmeyle alınan dosyanın karantina kaydı.
  String? _itemId;
  String? _error;

  @override
  void initState() {
    super.initState();
    widget.store.addListener(_sync);
    _sync();
  }

  @override
  void dispose() {
    widget.store.removeListener(_sync);
    super.dispose();
  }

  /// Dosyanın gerçekte nerede olduğuna bakar: karantinada, eski yerinde veya silinmiş.
  Future<void> _sync() async {
    if (_busy) return; // _run kendi sonucunu yazar
    final _Status status;
    try {
      if (await widget.store.holds(
        widget.path,
        widget.result.sha256,
        id: _itemId,
      )) {
        status = _Status.quarantined;
      } else if (_status == _Status.inPlace ||
          await File(widget.path).exists()) {
        status = _Status.inPlace;
      } else {
        status = _Status.deleted;
      }
    } on FileSystemException {
      return; // klasör okunamadı; son bilinen durum kalır
    }
    if (!mounted || _busy || status == _status) return;
    final restored = status == _Status.inPlace;
    setState(() {
      _status = status;
      if (restored) _itemId = null;
    });
    if (restored) widget.onRestored?.call();
  }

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
      final item = await widget.store.add(widget.path, widget.result);
      if (!mounted) return;
      setState(() {
        _itemId = item.id;
        _status = _Status.quarantined;
      });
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
    if (_status == _Status.deleted) {
      return const Text('Dosya karantinadan kalıcı olarak silindi.');
    }
    if (_status == _Status.quarantined) {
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
