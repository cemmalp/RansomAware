import 'package:flutter/material.dart';

import '../api/client.dart';
import '../api/models.dart';
import '../settings.dart';
import '../widgets/layout.dart';

/// Kullanıcı adı ve parola ile giriş. Parola saklanmaz, yalnızca sunucuya gönderilir.
class LoginScreen extends StatefulWidget {
  const LoginScreen({
    super.key,
    required this.settings,
    required this.buildApi,
    required this.onLogin,
    required this.onSettings,
    this.notice,
  });

  final ServerSettings settings;
  final ApiBuilder buildApi;
  final void Function(Session session) onLogin;
  final VoidCallback onSettings;

  /// Giriş ekranına neden dönüldüğü (ör. süresi dolan oturum).
  final String? notice;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _name = TextEditingController();
  final _password = TextEditingController();
  bool _busy = false;
  bool _hidden = true;
  String? _error;

  @override
  void dispose() {
    _name.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_busy) return;
    if (_name.text.trim().isEmpty || _password.text.isEmpty) {
      setState(() => _error = 'Kullanıcı adını ve parolayı yazın.');
      return;
    }
    if (widget.settings.uri == null) {
      setState(() => _error = 'Sunucu adresi geçersiz. Ayarlardan düzeltin.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    final api = widget.buildApi(widget.settings);
    Session? session;
    String? error;
    try {
      session = await api.login(_name.text.trim(), _password.text);
    } on ApiException catch (e) {
      error = e.message;
    } catch (_) {
      error = 'Sunucudan beklenmeyen yanıt geldi.';
    } finally {
      api.close();
    }
    if (!mounted) return;
    setState(() {
      _busy = false;
      _error = error;
    });
    if (session != null) widget.onLogin(session);
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final message = _error ?? widget.notice;
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 380),
              child: AutofillGroup(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Row(
                      children: [
                        Image.asset(
                          'assets/logo.png',
                          height: 36,
                          excludeFromSemantics: true,
                        ),
                        const SizedBox(width: 10),
                        Text('RansomAware', style: theme.textTheme.titleLarge),
                      ],
                    ),
                    const SizedBox(height: 24),
                    Panel(
                      padding: const EdgeInsets.all(24),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Text(
                            'Hesabınıza girin',
                            style: theme.textTheme.titleLarge,
                          ),
                          const SizedBox(height: 4),
                          Text(
                            'Tarama geçmişiniz hesabınızda saklanır.',
                            style: theme.textTheme.bodySmall,
                          ),
                          const SizedBox(height: 20),
                          Text(
                            'Kullanıcı adı',
                            style: theme.textTheme.labelMedium,
                          ),
                          const SizedBox(height: 6),
                          Semantics(
                            label: 'Kullanıcı adı',
                            child: TextField(
                              controller: _name,
                              enabled: !_busy,
                              autofocus: true,
                              autofillHints: const [AutofillHints.username],
                              autocorrect: false,
                              textInputAction: TextInputAction.next,
                            ),
                          ),
                          const SizedBox(height: 16),
                          Text('Parola', style: theme.textTheme.labelMedium),
                          const SizedBox(height: 6),
                          Semantics(
                            label: 'Parola',
                            child: TextField(
                              controller: _password,
                              enabled: !_busy,
                              obscureText: _hidden,
                              autofillHints: const [AutofillHints.password],
                              onSubmitted: (_) => _submit(),
                              decoration: InputDecoration(
                                suffixIcon: IconButton(
                                  tooltip: _hidden
                                      ? 'Parolayı göster'
                                      : 'Parolayı gizle',
                                  icon: Icon(
                                    _hidden
                                        ? Icons.visibility_outlined
                                        : Icons.visibility_off_outlined,
                                  ),
                                  onPressed: () =>
                                      setState(() => _hidden = !_hidden),
                                ),
                              ),
                            ),
                          ),
                          if (message != null) ...[
                            const SizedBox(height: 16),
                            ErrorNote(message),
                          ],
                          const SizedBox(height: 20),
                          FilledButton(
                            onPressed: _busy ? null : _submit,
                            child: Text(
                              _busy ? 'Giriş yapılıyor…' : 'Giriş yap',
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 12),
                    Align(
                      alignment: Alignment.centerLeft,
                      child: TextButton(
                        onPressed: _busy ? null : widget.onSettings,
                        child: const Text('Ayarlar'),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
