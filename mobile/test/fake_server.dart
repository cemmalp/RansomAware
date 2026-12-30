import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ransomaware_mobile/api/client.dart';
import 'package:ransomaware_mobile/history.dart';
import 'package:ransomaware_mobile/settings.dart';

import 'api_test.dart' show sampleResult;

/// Analiz sunucusunun bellekte çalışan taklidi: giriş, hesaba özel geçmiş, Auto Watch.
class FakeServer {
  final users = {'ayse': 'ayse-parola', 'mehmet': 'mehmet-parola'};
  final _history = <String, List<Map<String, dynamic>>>{};
  final requests = <http.BaseRequest>[];
  final analyzed = <String>[];
  String? lastMode;
  int _nextId = 1;

  bool down = false;
  bool sessionsValid = true;

  /// Sunucu istemcinin kullandığı adresi kabul etmiyor.
  bool refusesHost = false;
  bool watchAvailable = true;
  bool watching = false;

  /// `/v1/links` durumu; boşsa sanal makine kurulu değildir.
  String? linkMachine = 'ready';
  http.Response? linkReply;

  late final client = MockClient(_handle);

  RansomAwareApi api(ServerSettings s) =>
      RansomAwareApi(baseUrl: s.uri!, token: s.session?.token, client: client);

  HistoryStore historyOf(String user) => HistoryStore(
    () => RansomAwareApi(
      baseUrl: Uri.parse('http://127.0.0.1:8000'),
      token: 'token-$user',
      client: client,
    ),
  );

  /// Sunucunun yazdığı kayıtlar (ör. indirmeler) için.
  void record(String user, String kind, Map<String, dynamic> record) {
    (_history[user] ??= []).insert(0, {
      'id': _nextId++,
      'kind': kind,
      'created_at': '2026-12-29T10:00:00Z',
      'record': record,
    });
  }

  Future<http.Response> _handle(http.Request req) async {
    if (down) throw http.ClientException('refused');
    requests.add(req);
    if (refusesHost) return _json({'detail': 'Yalnızca yerel bağlantı.'}, 403);
    final path = req.url.path;
    if (path == '/v1/login') {
      final body = jsonDecode(req.body) as Map<String, dynamic>;
      final name = body['username'] as String;
      return users[name] == body['password']
          ? _json({'token': 'token-$name', 'username': name})
          : _json({'detail': 'Kullanıcı adı veya parola yanlış.'}, 401);
    }
    if (path == '/v1/register') {
      final body = jsonDecode(req.body) as Map<String, dynamic>;
      final name = body['username'] as String;
      if (users.containsKey(name)) {
        return _json({'detail': 'Bu kullanıcı adı alınmış: $name'}, 409);
      }
      users[name] = body['password'] as String;
      return _json({'token': 'token-$name', 'username': name}, 201);
    }
    final user = req.headers['Authorization']?.replaceFirst(
      'Bearer token-',
      '',
    );
    if (user == null || !users.containsKey(user) || !sessionsValid) {
      return _json(
        {'detail': 'Giriş yapmanız gerekiyor.'},
        401,
        {'www-authenticate': 'Bearer'},
      );
    }
    final kinds = req.url.queryParametersAll['kind'] ?? const [];
    final mine = _history[user] ??= [];
    switch ((req.method, path)) {
      case ('POST', '/v1/analyze'):
        lastMode = req.url.queryParameters['mode'];
        analyzed.add(
          RegExp(r'filename="([^"]+)"').firstMatch(req.body)!.group(1)!,
        );
        return _json(sampleResult());
      case ('GET', '/v1/links') || ('POST', '/v1/links/prepare'):
        if (linkMachine == null && req.method == 'POST') {
          return _json({'detail': 'Sanal makine kurulu değil.'}, 409);
        }
        return _json({
          'available': linkMachine != null,
          'state': linkMachine ?? 'off',
        });
      case ('POST', '/v1/links'):
        return linkReply!;
      case ('POST', '/v1/password'):
        final body = jsonDecode(req.body) as Map<String, dynamic>;
        if (users[user] != body['current_password']) {
          return _json({'detail': 'Şu anki parola yanlış.'}, 403);
        }
        users[user] = body['new_password'] as String;
        return http.Response('', 204);
      case ('GET', '/v1/history'):
        return _json([
          for (final r in mine)
            if (kinds.contains(r['kind'])) r,
        ]);
      case ('POST', '/v1/history'):
        final body = jsonDecode(req.body) as Map<String, dynamic>;
        record(
          user,
          body['kind'] as String,
          body['record'] as Map<String, dynamic>,
        );
        return _json({'id': _nextId - 1}, 201);
      case ('DELETE', '/v1/history'):
        mine.removeWhere((r) => kinds.contains(r['kind']));
        return http.Response('', 204);
      case ('DELETE', _):
        mine.removeWhere((r) => path.endsWith('/${r['id']}'));
        return http.Response('', 204);
      case ('POST', '/v1/downloads'):
        watching = (jsonDecode(req.body) as Map)['enabled'] as bool;
        return _json({'available': watchAvailable, 'enabled': watching});
      case ('GET', '/v1/downloads'):
        return _json({'available': watchAvailable, 'enabled': watching});
      default:
        return http.Response('', 204);
    }
  }

  static http.Response _json(
    Object body, [
    int code = 200,
    Map<String, String> headers = const {},
  ]) => http.Response.bytes(
    utf8.encode(jsonEncode(body)),
    code,
    headers: {'content-type': 'application/json; charset=utf-8', ...headers},
  );
}

extension ScanWait on WidgetTester {
  /// `runAsync` içinde çağrılır: dosya gerçek diskten okunur ve sonuç, tarama ekranı
  /// görülebilsin diye en erken 2 saniyede gelir (`FileScanController.minBusy`).
  Future<void> waitForScan() async {
    for (var i = 0; i < 25; i++) {
      await Future<void>.delayed(const Duration(milliseconds: 100));
      await pump(const Duration(milliseconds: 100));
    }
  }
}
