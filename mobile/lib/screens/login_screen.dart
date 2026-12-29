import 'package:flutter/material.dart';

import '../api/client.dart';
import '../api/models.dart';
import '../settings.dart';
import '../widgets/layout.dart';
import '../widgets/password_field.dart';

/// Giriş ve yeni hesap açma. Parola saklanmaz, yalnızca sunucuya gönderilir.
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

  /// Sunucuya ulaşılamadığında hata kutusundan açılır; normalde ekranda ayar düğmesi yoktur.
  final VoidCallback onSettings;

  /// Giriş ekranına neden dönüldüğü (ör. süresi dolan oturum).
  final String? notice;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _name = TextEditingController();
  final _password = TextEditingController();
  final _again = TextEditingController();

  /// Giriş yerine hesap açma formu gösteriliyor.
  bool _creating = false;
  bool _busy = false;

  /// Hata yanlış adres veya API anahtarından kaynaklanıyor olabilir.
  bool _serverProblem = false;
  String? _error;

  @override
  void dispose() {
    _name.dispose();
    _password.dispose();
    _again.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_busy) return;
    final problem = _name.text.trim().isEmpty || _password.text.isEmpty
        ? 'Kullanıcı adını ve parolayı yazın.'
        : widget.settings.uri == null
        ? 'Sunucu adresi geçersiz.'
        : _creating
        ? newPasswordProblem(_password.text, _again.text)
        : null;
    if (problem != null) {
      setState(() {
        _error = problem;
        _serverProblem = widget.settings.uri == null;
      });
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    final api = widget.buildApi(widget.settings);
    Session? session;
    String? error;
    var serverProblem = false;
    try {
      final enter = _creating ? api.register : api.login;
      session = await enter(_name.text.trim(), _password.text);
    } on ApiException catch (e) {
      error = e.message;
      // 403: sunucu bu adresten gelen isteği kabul etmiyor.
      serverProblem =
          e.statusCode == null ||
          e.statusCode == 403 ||
          e.message.contains('API anahtarı');
    } catch (_) {
      error = 'Sunucudan beklenmeyen yanıt geldi.';
    } finally {
      api.close();
    }
    if (!mounted) return;
    setState(() {
      _busy = false;
      _error = error;
      _serverProblem = serverProblem;
    });
    if (session != null) widget.onLogin(session);
  }

  /// Yazılan ad kalır, parolalar silinir.
  void _switchForm() => setState(() {
    _creating = !_creating;
    _error = null;
    _password.clear();
    _again.clear();
  });

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final message = _error ?? (_creating ? null : widget.notice);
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
                            _creating ? 'Hesap oluşturun' : 'Hesabınıza girin',
                            style: theme.textTheme.titleLarge,
                          ),
                          const SizedBox(height: 4),
                          Text(
                            'Tarama geçmişiniz hesabınızda saklanır.',
                            style: theme.textTheme.bodySmall,
                          ),
                          const SizedBox(height: 20),
                          LabeledField(
                            label: 'Kullanıcı adı',
                            child: TextField(
                              controller: _name,
                              enabled: !_busy,
                              autofocus: true,
                              autofillHints: [
                                _creating
                                    ? AutofillHints.newUsername
                                    : AutofillHints.username,
                              ],
                              autocorrect: false,
                              textInputAction: TextInputAction.next,
                              decoration: InputDecoration(
                                helperText: _creating
                                    ? 'a-z harfleri, rakam, nokta, tire; en az 3 karakter'
                                    : null,
                              ),
                            ),
                          ),
                          const SizedBox(height: 16),
                          PasswordField(
                            key: ValueKey(_creating),
                            label: _creating
                                ? 'Parola (en az $minPasswordLength karakter)'
                                : 'Parola',
                            controller: _password,
                            enabled: !_busy,
                            isNew: _creating,
                            onSubmitted: _creating ? null : _submit,
                          ),
                          if (_creating) ...[
                            const SizedBox(height: 16),
                            PasswordField(
                              label: 'Parola (tekrar)',
                              controller: _again,
                              enabled: !_busy,
                              isNew: true,
                              onSubmitted: _submit,
                            ),
                          ],
                          if (message != null) ...[
                            const SizedBox(height: 16),
                            ErrorNote(
                              message,
                              action: _error != null && _serverProblem
                                  ? TextButton(
                                      onPressed: widget.onSettings,
                                      child: const Text('Sunucu ayarları'),
                                    )
                                  : null,
                            ),
                          ],
                          const SizedBox(height: 20),
                          FilledButton(
                            onPressed: _busy ? null : _submit,
                            child: Text(switch ((_creating, _busy)) {
                              (true, true) => 'Hesap oluşturuluyor…',
                              (true, false) => 'Hesap oluştur',
                              (false, true) => 'Giriş yapılıyor…',
                              (false, false) => 'Giriş yap',
                            }),
                          ),
                          const SizedBox(height: 12),
                          Wrap(
                            alignment: WrapAlignment.center,
                            crossAxisAlignment: WrapCrossAlignment.center,
                            children: [
                              Text(
                                _creating
                                    ? 'Zaten hesabınız var mı?'
                                    : 'Hesabınız yok mu?',
                                style: theme.textTheme.bodySmall,
                              ),
                              TextButton(
                                onPressed: _busy ? null : _switchForm,
                                child: Text(
                                  _creating ? 'Giriş yapın' : 'Hesap oluşturun',
                                ),
                              ),
                            ],
                          ),
                        ],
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
