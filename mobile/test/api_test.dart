import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ransomaware_mobile/api/client.dart';
import 'package:ransomaware_mobile/api/models.dart';

Map<String, dynamic> sampleResult({String risk = 'yuksek_risk'}) => {
  'sha256': 'a' * 64,
  'file_name': 'fatura.pdf.exe',
  'size': 21,
  'risk_level': risk,
  'risk_label': 'Yüksek Risk',
  'risk_score': 93,
  'explanation': 'Gölge kopyaları silen komutlar bulundu.',
  'model_probability': 0.93,
  'findings': [
    {
      'id': 'S-recovery_inhibition',
      'source': 'static',
      'severity': 'high',
      'description': 'Gölge kopya silme',
    },
  ],
  'notes': <String>[],
  'mode': 'model',
  'rounds': 0,
  'duration_s': 0.1,
  'analyzed_at': '2026-12-17T10:00:00Z',
};

void main() {
  late File sample;

  setUp(() async {
    sample = File(
      '${(await Directory.systemTemp.createTemp('ra_test')).path}/x.bin',
    )..writeAsBytesSync(utf8.encode('sentetik test icerigi'));
  });

  tearDown(() => sample.parent.deleteSync(recursive: true));

  test('parses result and never treats unknown risk as safe', () {
    final r = AnalysisResult.fromJson(sampleResult());
    expect(r.riskLevel, RiskLevel.highRisk);
    expect(r.findings.single.severity, Severity.high);
    expect(r.modelProbability, closeTo(0.93, 1e-9));
    expect(r.riskScore, 93);
    expect(AnalysisResult.fromJson(r.toJson()).riskScore, 93);

    expect(
      AnalysisResult.fromJson(sampleResult(risk: 'bilinmeyen')).riskLevel,
      RiskLevel.uncertain,
    );
  });

  test('analyzeFile sends mode, api key and the file', () async {
    late http.Request seen;
    final api = RansomAwareApi(
      baseUrl: Uri.parse('http://10.0.2.2:8000/'),
      apiKey: 'anahtar',
      client: MockClient((req) async {
        seen = req;
        return http.Response(
          jsonEncode(sampleResult()),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }),
    );

    final r = await api.analyzeFile(
      sample.path,
      fileName: 'fatura.pdf.exe',
      mode: AnalysisMode.model,
    );

    expect(r.fileName, 'fatura.pdf.exe');
    expect(seen.url.toString(), 'http://10.0.2.2:8000/v1/analyze?mode=model');
    expect(seen.headers['X-API-Key'], 'anahtar');
    expect(seen.body, contains('filename="fatura.pdf.exe"'));
    expect(seen.body, contains('sentetik test icerigi'));
  });

  test('maps HTTP errors to Turkish messages', () async {
    RansomAwareApi apiReturning(int code, [String body = '{}']) =>
        RansomAwareApi(
          baseUrl: Uri.parse('http://localhost:8000'),
          client: MockClient(
            (_) async => http.Response.bytes(utf8.encode(body), code),
          ),
        );

    await expectLater(
      apiReturning(401).health(),
      throwsA(
        isA<ApiException>().having(
          (e) => e.message,
          'message',
          contains('API anahtarı'),
        ),
      ),
    );
    await expectLater(
      apiReturning(
        503,
        '{"detail":"Ajanlı analiz şu an kullanılamıyor"}',
      ).analyzeFile(sample.path, fileName: 'x.bin'),
      throwsA(
        isA<ApiException>().having(
          (e) => e.message,
          'message',
          contains('kullanılamıyor'),
        ),
      ),
    );
  });

  test('connection failure gives a friendly message', () async {
    final api = RansomAwareApi(
      baseUrl: Uri.parse('http://localhost:8000'),
      client: MockClient((_) async => throw http.ClientException('refused')),
    );
    await expectLater(
      api.health(),
      throwsA(
        isA<ApiException>().having(
          (e) => e.message,
          'message',
          contains('bağlanılamadı'),
        ),
      ),
    );
  });
}
