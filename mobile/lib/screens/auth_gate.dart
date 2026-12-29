import 'dart:async';

import 'package:flutter/material.dart';

import '../api/client.dart';
import '../api/models.dart';
import '../settings.dart';
import '../widgets/settings_dialog.dart';
import 'home_screen.dart';
import 'login_screen.dart';

/// Oturum varsa ana ekranı, yoksa giriş ekranını gösterir; ayarları ve oturumu saklar.
class AuthGate extends StatefulWidget {
  const AuthGate({
    super.key,
    required this.settingsStore,
    this.buildApi = defaultApiBuilder,
    this.showAutoWatch,
  });

  final SettingsStore settingsStore;
  final ApiBuilder buildApi;
  final bool? showAutoWatch;

  @override
  State<AuthGate> createState() => _AuthGateState();
}

class _AuthGateState extends State<AuthGate> {
  ServerSettings? _settings;
  String? _notice;

  @override
  void initState() {
    super.initState();
    widget.settingsStore.load().then((s) {
      if (mounted) setState(() => _settings = s);
    });
  }

  Future<void> _apply(ServerSettings settings, {String? notice}) async {
    setState(() {
      _settings = settings;
      _notice = notice;
    });
    await widget.settingsStore.save(settings);
  }

  /// İstemci [settings] içindeki oturuma bağlı kalır; sonradan başka hesaba geçilse bile
  /// süren bir taramanın kaydı yeni hesaba yazılmaz.
  RansomAwareApi _apiFor(ServerSettings settings) =>
      widget.buildApi(settings)..onSessionExpired = () => _expired(settings);

  void _expired(ServerSettings settings) {
    final current = _settings;
    if (!mounted || current == null || current.session == null) return;
    if (current.session!.token != settings.session?.token) return;
    _leave(current, notice: 'Oturum sona erdi. Yeniden giriş yapın.');
  }

  void _logout() {
    final settings = _settings!;
    unawaited(_endOnServer(settings));
    _leave(settings);
  }

  void _leave(ServerSettings settings, {String? notice}) {
    Navigator.of(context).popUntil((route) => route.isFirst);
    _apply(settings.withSession(null), notice: notice);
  }

  /// Sunucuya ulaşılamasa da cihazdaki oturum silinir.
  Future<void> _endOnServer(ServerSettings settings) async {
    final api = widget.buildApi(settings);
    try {
      await api.logout();
    } on ApiException catch (e) {
      debugPrint('Sunucudaki oturum kapatılamadı: $e');
    } finally {
      api.close();
    }
  }

  Future<void> _openSettings() async {
    final current = _settings!;
    final updated = await showDialog<ServerSettings>(
      context: context,
      builder: (_) =>
          SettingsDialog(initial: current, buildApi: widget.buildApi),
    );
    if (updated == null || !mounted) return;
    // Oturum anahtarı yalnızca verildiği sunucuya gönderilir.
    final sameServer = updated.baseUrl == current.baseUrl;
    if (!sameServer && current.session != null) {
      unawaited(_endOnServer(current));
    }
    await _apply(updated.withSession(sameServer ? current.session : null));
  }

  @override
  Widget build(BuildContext context) {
    final settings = _settings;
    if (settings == null) {
      return const Scaffold(body: Center(child: CircularProgressIndicator()));
    }
    final Session? session = settings.session;
    if (session == null || settings.uri == null) {
      return LoginScreen(
        settings: settings,
        buildApi: widget.buildApi,
        notice: _notice,
        onSettings: _openSettings,
        onLogin: (s) => _apply(settings.withSession(s)),
      );
    }
    return HomeScreen(
      key: ObjectKey(settings), // hesap değişince önceki sonuç ekranda kalmaz
      username: session.username,
      createApi: () => _apiFor(settings),
      onSettings: _openSettings,
      onLogout: _logout,
      showAutoWatch: widget.showAutoWatch,
    );
  }
}
