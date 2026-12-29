import 'package:flutter/material.dart';

import '../api/client.dart';
import 'layout.dart';
import 'password_field.dart';

/// Parola değiştirme penceresini açar; değişirse bunu bildirir.
Future<void> changePassword(
  BuildContext context,
  RansomAwareApi Function() createApi,
) async {
  final changed = await showDialog<bool>(
    context: context,
    builder: (_) => ChangePasswordDialog(createApi: createApi),
  );
  if (changed != true || !context.mounted) return;
  ScaffoldMessenger.of(context).showSnackBar(
    const SnackBar(
      content: Text(
        'Parolanız değişti. Hesabınızın diğer oturumları kapatıldı.',
      ),
    ),
  );
}

class ChangePasswordDialog extends StatefulWidget {
  const ChangePasswordDialog({super.key, required this.createApi});

  final RansomAwareApi Function() createApi;

  @override
  State<ChangePasswordDialog> createState() => _ChangePasswordDialogState();
}

class _ChangePasswordDialogState extends State<ChangePasswordDialog> {
  final _current = TextEditingController();
  final _next = TextEditingController();
  final _again = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _current.dispose();
    _next.dispose();
    _again.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_busy) return;
    final problem = _current.text.isEmpty
        ? 'Şu anki parolanızı yazın.'
        : newPasswordProblem(_next.text, _again.text);
    setState(() {
      _error = problem;
      _busy = problem == null;
    });
    if (problem != null) return;
    final api = widget.createApi();
    String? error;
    try {
      await api.changePassword(_current.text, _next.text);
    } on ApiException catch (e) {
      error = e.message;
    } catch (_) {
      error = 'Parola değiştirilemedi.';
    } finally {
      api.close();
    }
    if (!mounted) return;
    if (error == null) return Navigator.pop(context, true);
    setState(() {
      _busy = false;
      _error = error;
    });
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Parolayı değiştir'),
    content: SizedBox(
      width: 380,
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            PasswordField(
              label: 'Şu anki parola',
              controller: _current,
              enabled: !_busy,
              autofocus: true,
            ),
            const SizedBox(height: 16),
            PasswordField(
              label: 'Yeni parola (en az $minPasswordLength karakter)',
              controller: _next,
              enabled: !_busy,
              isNew: true,
            ),
            const SizedBox(height: 16),
            PasswordField(
              label: 'Yeni parola (tekrar)',
              controller: _again,
              enabled: !_busy,
              isNew: true,
              onSubmitted: _submit,
            ),
            if (_error case final error?) ...[
              const SizedBox(height: 16),
              ErrorNote(error),
            ],
          ],
        ),
      ),
    ),
    actions: [
      TextButton(
        onPressed: _busy ? null : () => Navigator.pop(context, false),
        child: const Text('Vazgeç'),
      ),
      FilledButton(
        onPressed: _busy ? null : _submit,
        child: Text(_busy ? 'Değiştiriliyor…' : 'Parolayı değiştir'),
      ),
    ],
  );
}
