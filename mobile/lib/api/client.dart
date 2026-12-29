import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

import 'models.dart';

/// Kullanıcıya gösterilebilecek, Türkçe mesajlı API hatası.
class ApiException implements Exception {
  const ApiException(this.message, {this.statusCode});

  final String message;
  final int? statusCode;

  @override
  String toString() => message;
}

/// RansomAware analiz sunucusunun istemcisi.
///
/// Dosya telefonda incelenmez veya açılmaz; baytları olduğu gibi sunucuya gönderilir.
class RansomAwareApi {
  RansomAwareApi({
    required Uri baseUrl,
    String? apiKey,
    this._token,
    http.Client? client,
  }) : _base = baseUrl,
       _apiKey = (apiKey == null || apiKey.isEmpty) ? null : apiKey,
       _client = client ?? http.Client();

  final Uri _base;
  final String? _apiKey;
  final String? _token;
  final http.Client _client;

  /// Sunucu oturumu kabul etmediğinde çağrılır; uygulama giriş ekranına döner.
  void Function()? onSessionExpired;

  static const _shortTimeout = Duration(seconds: 10);

  /// Ajanlı analiz birkaç dakika sürebilir.
  static const _analyzeTimeout = Duration(minutes: 6);

  /// Sanal makinenin açılması, indirme ve ajanlı analiz birlikte.
  static const _linkTimeout = Duration(minutes: 14);

  static const _chatTimeout = Duration(minutes: 2);

  Map<String, String> get _headers => {
    if (_apiKey != null) 'X-API-Key': _apiKey,
    if (_token != null) 'Authorization': 'Bearer $_token',
  };

  Uri _uri(String path, [Map<String, dynamic>? query]) => _base.replace(
    path: '${_base.path.replaceAll(RegExp(r'/+$'), '')}$path',
    queryParameters: query,
  );

  Future<void> health() async {
    final resp = await _send(
      () => _client.get(_uri('/v1/health'), headers: _headers),
      _shortTimeout,
    );
    _check(resp);
  }

  Future<AnalysisResult> analyzeFile(
    String path, {
    required String fileName,
    AnalysisMode mode = AnalysisMode.dual,
  }) async {
    final request =
        http.MultipartRequest('POST', _uri('/v1/analyze', {'mode': mode.wire}))
          ..headers.addAll(_headers)
          ..files.add(
            await http.MultipartFile.fromPath('file', path, filename: fileName),
          );
    final resp = await _send(
      () async => http.Response.fromStream(await _client.send(request)),
      _analyzeTimeout,
    );
    _check(resp);
    return AnalysisResult.fromJson(_decode(resp));
  }

  /// Taranmış dosya hakkında asistana soru sorar. Dosya yeniden gönderilmez; sunucu
  /// yalnızca sakladığı kanıtı kullanır.
  Future<ChatReply> chat({
    required AnalysisResult result,
    required List<ChatMessage> messages,
  }) async {
    final resp = await _post('/v1/chat', {
      'sha256': result.sha256,
      'risk_level': result.riskLevel.wire,
      'explanation': result.explanation,
      'messages': [for (final m in messages) m.toJson()],
    }, timeout: _chatTimeout);
    return ChatReply.fromJson(_decode(resp));
  }

  // ---------------------------------------------------------------- hesap

  Future<Session> login(String username, String password) =>
      _enter('/v1/login', username, password);

  /// Yeni hesap açar ve hemen giriş yapar.
  Future<Session> register(String username, String password) =>
      _enter('/v1/register', username, password);

  /// Hesabın diğer cihazlardaki oturumları kapanır, bu oturum açık kalır.
  Future<void> changePassword(String current, String next) => _post(
    '/v1/password',
    {'current_password': current, 'new_password': next},
  );

  Future<Session> _enter(String path, String username, String password) async {
    final resp = await _post(path, {
      'username': username,
      'password': password,
    });
    return Session.fromJson(_decode(resp));
  }

  Future<void> logout() => _post('/v1/logout', const {});

  /// Giriş yapan kullanıcının kayıtları; en yeni başta. [kinds]: scan, folder, download.
  Future<List<Map<String, dynamic>>> history(Iterable<String> kinds) async {
    final resp = await _send(
      () =>
          _client.get(_uri('/v1/history', {'kind': kinds}), headers: _headers),
      _shortTimeout,
    );
    _check(resp);
    final body = jsonDecode(utf8.decode(resp.bodyBytes));
    return [
      for (final item in body as List<dynamic>) item as Map<String, dynamic>,
    ];
  }

  Future<void> addHistory(String kind, Map<String, dynamic> record) =>
      _post('/v1/history', {'kind': kind, 'record': record});

  Future<void> removeHistory(int id) => _delete(_uri('/v1/history/$id'));

  Future<void> clearHistory(Iterable<String> kinds) =>
      _delete(_uri('/v1/history', {'kind': kinds}));

  // ---------------------------------------------------------------- link kontrolü

  Future<LinkMachine> linkMachine() async {
    final resp = await _send(
      () => _client.get(_uri('/v1/links'), headers: _headers),
      _shortTimeout,
    );
    _check(resp);
    return LinkMachine.fromJson(_decode(resp));
  }

  /// Sanal makineyi arka planda açtırır; açılmasını beklemez.
  Future<LinkMachine> prepareLinks() async =>
      LinkMachine.fromJson(_decode(await _post('/v1/links/prepare', const {})));

  /// Dosyayı bu cihaz değil, sunucudaki sanal makine indirir.
  Future<LinkResult> checkLink(
    String url, {
    AnalysisMode mode = AnalysisMode.model,
  }) async {
    final resp = await _post('/v1/links', {
      'url': url,
      'mode': mode.wire,
    }, timeout: _linkTimeout);
    return LinkResult.fromJson(_decode(resp));
  }

  // ---------------------------------------------------------------- Auto Watch

  Future<AutoWatchStatus> autoWatch() async {
    final resp = await _send(
      () => _client.get(_uri('/v1/downloads'), headers: _headers),
      _shortTimeout,
    );
    _check(resp);
    return AutoWatchStatus.fromJson(_decode(resp));
  }

  /// İlk açılışta sunucu modeli yüklediği için daha uzun beklenir.
  Future<AutoWatchStatus> setAutoWatch(bool enabled) async {
    final resp = await _post('/v1/downloads', {
      'enabled': enabled,
    }, timeout: const Duration(minutes: 1));
    return AutoWatchStatus.fromJson(_decode(resp));
  }

  void close() => _client.close();

  // ---------------------------------------------------------------- yardımcılar

  Future<http.Response> _post(
    String path,
    Map<String, dynamic> body, {
    Duration timeout = _shortTimeout,
  }) async {
    final resp = await _send(
      () => _client.post(
        _uri(path),
        headers: {..._headers, 'Content-Type': 'application/json'},
        body: jsonEncode(body),
      ),
      timeout,
    );
    _check(resp);
    return resp;
  }

  Future<void> _delete(Uri uri) async => _check(
    await _send(() => _client.delete(uri, headers: _headers), _shortTimeout),
  );

  Future<http.Response> _send(
    Future<http.Response> Function() call,
    Duration timeout,
  ) async {
    try {
      return await call().timeout(timeout);
    } on TimeoutException {
      throw const ApiException('Sunucu zamanında yanıt vermedi.');
    } on SocketException {
      throw const ApiException(
        'Sunucuya bağlanılamadı. Adresi ve ağ bağlantısını kontrol edin.',
      );
    } on http.ClientException {
      throw const ApiException(
        'Sunucuya bağlanılamadı. Adresi ve ağ bağlantısını kontrol edin.',
      );
    }
  }

  void _check(http.Response resp) {
    if (resp.statusCode >= 200 && resp.statusCode < 300) return;
    // Sunucu bu başlığı yalnızca oturum hatasında gönderir; API anahtarı hatasında göndermez.
    if (resp.statusCode == 401 && resp.headers['www-authenticate'] != null) {
      onSessionExpired?.call();
    }
    final message = switch (resp.statusCode) {
      401 => _detail(resp) ?? 'API anahtarı geçersiz veya eksik.',
      413 => 'Dosya sunucunun kabul ettiği boyut sınırını aşıyor.',
      _ => _detail(resp) ?? 'Sunucu hatası (${resp.statusCode}).',
    };
    throw ApiException(message, statusCode: resp.statusCode);
  }

  String? _detail(http.Response resp) {
    try {
      final detail = _decode(resp)['detail'];
      return detail is String ? detail : null;
    } on FormatException {
      return null;
    }
  }

  Map<String, dynamic> _decode(http.Response resp) {
    final body = jsonDecode(utf8.decode(resp.bodyBytes));
    if (body is! Map<String, dynamic>) {
      throw const FormatException('Beklenmeyen yanıt');
    }
    return body;
  }
}
