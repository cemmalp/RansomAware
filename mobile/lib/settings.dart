import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api/client.dart';
import 'api/models.dart';

/// Sunucu adresi, API anahtarı ve açık oturum.
///
/// Adres düz ayar olarak, API anahtarı ve oturum ise cihazın güvenli deposunda
/// (Android Keystore / iOS Keychain) saklanır.
class ServerSettings {
  const ServerSettings({required this.baseUrl, this.apiKey = '', this.session});

  /// Android emülatöründe 10.0.2.2, geliştirme bilgisayarının kendisidir;
  /// masaüstünde sunucu aynı makinede çalıştığı için 127.0.0.1 kullanılır.
  /// Gerçek telefonda adres Ayarlar ekranından girilir.
  static String get defaultBaseUrl =>
      !kIsWeb && defaultTargetPlatform == TargetPlatform.android
      ? 'http://10.0.2.2:8000'
      : 'http://127.0.0.1:8000';

  final String baseUrl;
  final String apiKey;

  /// Giriş yapılmadıysa boştur.
  final Session? session;

  ServerSettings withSession(Session? session) =>
      ServerSettings(baseUrl: baseUrl, apiKey: apiKey, session: session);

  Uri? get uri {
    final u = Uri.tryParse(baseUrl.trim());
    if (u == null ||
        !(u.scheme == 'http' || u.scheme == 'https') ||
        u.host.isEmpty) {
      return null;
    }
    return u;
  }
}

typedef ApiBuilder = RansomAwareApi Function(ServerSettings settings);

RansomAwareApi defaultApiBuilder(ServerSettings s) =>
    RansomAwareApi(baseUrl: s.uri!, apiKey: s.apiKey, token: s.session?.token);

class SettingsStore {
  SettingsStore({FlutterSecureStorage? secure})
    : _secure = secure ?? const FlutterSecureStorage();

  static const _urlKey = 'server_base_url';
  static const _apiKeyKey = 'server_api_key';
  static const _tokenKey = 'session_token';
  static const _userKey = 'session_user';

  final FlutterSecureStorage _secure;

  Future<ServerSettings> load() async {
    final prefs = await SharedPreferences.getInstance();
    final token = await _secure.read(key: _tokenKey);
    final user = await _secure.read(key: _userKey);
    return ServerSettings(
      baseUrl: prefs.getString(_urlKey) ?? ServerSettings.defaultBaseUrl,
      apiKey: await _secure.read(key: _apiKeyKey) ?? '',
      session: token == null || user == null
          ? null
          : Session(token: token, username: user),
    );
  }

  Future<void> save(ServerSettings s) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_urlKey, s.baseUrl.trim());
    await _write(_apiKeyKey, s.apiKey);
    await _write(_tokenKey, s.session?.token ?? '');
    await _write(_userKey, s.session?.username ?? '');
  }

  Future<void> _write(String key, String value) => value.isEmpty
      ? _secure.delete(key: key)
      : _secure.write(key: key, value: value);
}
