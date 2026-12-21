import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ransomaware_mobile/api/client.dart';
import 'package:ransomaware_mobile/main.dart';
import 'package:ransomaware_mobile/screens/home_screen.dart';
import 'package:ransomaware_mobile/settings.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api_test.dart' show sampleResult;

class _MemoryStore extends SettingsStore {
  ServerSettings value = ServerSettings(baseUrl: ServerSettings.defaultBaseUrl);

  @override
  Future<ServerSettings> load() async => value;

  @override
  Future<void> save(ServerSettings s) async => value = s;
}

void main() {
  testWidgets('pick a file, analyze it and show the verdict', (tester) async {
    SharedPreferences.setMockInitialValues({});
    final dir = Directory.systemTemp.createTempSync('ra_widget');
    addTearDown(() => dir.deleteSync(recursive: true));
    final file = File('${dir.path}/fatura.pdf.exe')
      ..writeAsBytesSync(utf8.encode('sentetik'));

    String? sentMode;
    final store = _MemoryStore();
    await tester.pumpWidget(
      RansomAwareApp(
        settingsStore: store,
        home: HomeScreen(
          settingsStore: store,
          pickFile: () async =>
              PickedFile(path: file.path, name: 'fatura.pdf.exe', size: 8),
          buildApi: (s) => RansomAwareApi(
            baseUrl: s.uri!,
            client: MockClient((req) async {
              sentMode = req.url.queryParameters['mode'];
              return http.Response(
                jsonEncode(sampleResult()),
                200,
                headers: {'content-type': 'application/json; charset=utf-8'},
              );
            }),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Şüpheli dosyayı açmadan kontrol edin'), findsOneWidget);
    final analyze = find.widgetWithText(FilledButton, 'Kontrol et');
    expect(
      tester.widget<FilledButton>(analyze).onPressed,
      isNull,
    ); // dosya seçilmeden kapalı

    await tester.tap(find.text('Dosya seç'));
    await tester.pumpAndSettle();
    expect(find.text('fatura.pdf.exe'), findsOneWidget);

    await tester.tap(find.text('Hızlı'));
    await tester.pumpAndSettle();
    await tester.runAsync(() async {
      await tester.tap(analyze);
      await Future<void>.delayed(const Duration(milliseconds: 300));
    });
    await tester.pumpAndSettle();

    expect(sentMode, 'model');
    expect(find.text('Yüksek Risk'), findsOneWidget);
    expect(find.text('Gölge kopya silme'), findsOneWidget);
    expect(find.textContaining('Açmayın'), findsOneWidget);

    // Sonuç geçmişe de kaydedilir.
    await tester.tap(find.byTooltip('Geçmiş'));
    await tester.pumpAndSettle();
    expect(find.text('fatura.pdf.exe'), findsOneWidget);
    expect(find.textContaining('Yüksek Risk ·'), findsOneWidget);
  });
}
