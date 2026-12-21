import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api/client.dart';

/// Sunucu adresi ve API anahtarı.
///
/// Adres düz ayar olarak, API anahtarı ise cihazın güvenli deposunda
/// (Android Keystore / iOS Keychain) saklanır.
class ServerSettings {
  const ServerSettings({required this.baseUrl, this.apiKey = ''});

  /// Android emülatöründe 10.0.2.2, geliştirme bilgisayarının kendisidir;
  /// masaüstünde sunucu aynı makinede çalıştığı için 127.0.0.1 kullanılır.
  /// Gerçek telefonda adres Ayarlar ekranından girilir.
  static String get defaultBaseUrl =>
      !kIsWeb && defaultTargetPlatform == TargetPlatform.android
      ? 'http://10.0.2.2:8000'
      : 'http://127.0.0.1:8000';

  final String baseUrl;
  final String apiKey;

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
    RansomAwareApi(baseUrl: s.uri!, apiKey: s.apiKey);

class SettingsStore {
  SettingsStore({FlutterSecureStorage? secure})
    : _secure = secure ?? const FlutterSecureStorage();

  static const _urlKey = 'server_base_url';
  static const _apiKeyKey = 'server_api_key';

  final FlutterSecureStorage _secure;

  Future<ServerSettings> load() async {
    final prefs = await SharedPreferences.getInstance();
    return ServerSettings(
      baseUrl: prefs.getString(_urlKey) ?? ServerSettings.defaultBaseUrl,
      apiKey: await _secure.read(key: _apiKeyKey) ?? '',
    );
  }

  Future<void> save(ServerSettings s) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_urlKey, s.baseUrl.trim());
    if (s.apiKey.isEmpty) {
      await _secure.delete(key: _apiKeyKey);
    } else {
      await _secure.write(key: _apiKeyKey, value: s.apiKey);
    }
  }
}
