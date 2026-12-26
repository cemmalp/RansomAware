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
  RansomAwareApi({required Uri baseUrl, String? apiKey, http.Client? client})
    : _base = baseUrl,
      _apiKey = (apiKey == null || apiKey.isEmpty) ? null : apiKey,
      _client = client ?? http.Client();

  final Uri _base;
  final String? _apiKey;
  final http.Client _client;

  static const _healthTimeout = Duration(seconds: 10);

  /// Ajanlı analiz birkaç dakika sürebilir.
  static const _analyzeTimeout = Duration(minutes: 6);

  static const _chatTimeout = Duration(minutes: 2);

  Map<String, String> get _headers => {
    if (_apiKey != null) 'X-API-Key': _apiKey,
  };

  Uri _uri(String path, [Map<String, String>? query]) => _base.replace(
    path: '${_base.path.replaceAll(RegExp(r'/+$'), '')}$path',
    queryParameters: query,
  );

  Future<bool> health() async {
    final resp = await _send(
      () => _client.get(_uri('/v1/health'), headers: _headers),
      _healthTimeout,
    );
    _check(resp);
    return true;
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
    final body = jsonEncode({
      'sha256': result.sha256,
      'risk_level': result.riskLevel.wire,
      'explanation': result.explanation,
      'messages': [for (final m in messages) m.toJson()],
    });
    final resp = await _send(
      () => _client.post(
        _uri('/v1/chat'),
        headers: {..._headers, 'Content-Type': 'application/json'},
        body: body,
      ),
      _chatTimeout,
    );
    _check(resp);
    return ChatReply.fromJson(_decode(resp));
  }

  void close() => _client.close();

  // ---------------------------------------------------------------- yardımcılar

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
    final message = switch (resp.statusCode) {
      401 => 'API anahtarı geçersiz veya eksik.',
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
