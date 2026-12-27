import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ransomaware_mobile/api/client.dart';
import 'package:ransomaware_mobile/main.dart';
import 'package:ransomaware_mobile/pickers.dart';
import 'package:ransomaware_mobile/screens/home_screen.dart';
import 'package:ransomaware_mobile/settings.dart';
import 'package:ransomaware_mobile/share.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api_test.dart' show sampleResult;

class _MemoryStore extends SettingsStore {
  ServerSettings value = ServerSettings(baseUrl: ServerSettings.defaultBaseUrl);

  @override
  Future<ServerSettings> load() async => value;

  @override
  Future<void> save(ServerSettings s) async => value = s;
}

class _FakeShare implements ShareSource {
  void Function(SharedFileEvent)? onShared;
  bool disposed = false;

  @override
  void listen(void Function(SharedFileEvent) cb) => onShared = cb;

  @override
  void dispose() => disposed = true;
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

  testWidgets('a file shared from another app is scanned right away', (
    tester,
  ) async {
    SharedPreferences.setMockInitialValues({});
    final dir = Directory.systemTemp.createTempSync('ra_share');
    addTearDown(() => dir.deleteSync(recursive: true));
    final file = File('${dir.path}/fatura.pdf.exe')
      ..writeAsBytesSync(utf8.encode('sentetik'));

    final share = _FakeShare();
    final store = _MemoryStore();
    var requests = 0;
    String? sentName;
    await tester.pumpWidget(
      RansomAwareApp(
        settingsStore: store,
        home: HomeScreen(
          settingsStore: store,
          shareSource: share,
          buildApi: (s) => RansomAwareApi(
            baseUrl: s.uri!,
            client: MockClient((req) async {
              requests++;
              sentName = RegExp(r'filename="([^"]+)"')
                  .firstMatch(req.body)
                  ?.group(1);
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

    // Bağlantı paylaşılırsa tarama yapılmaz, nedeni gösterilir.
    share.onShared!(
      const SharedFileEvent(id: 1, error: 'Yalnızca dosya paylaşılabilir.'),
    );
    await tester.pumpAndSettle();
    expect(find.text('Yalnızca dosya paylaşılabilir.'), findsOneWidget);
    expect(requests, 0);

    await tester.runAsync(() async {
      share.onShared!(
        SharedFileEvent(
          id: 2,
          path: file.path,
          name: 'fatura.pdf.exe',
          size: 8,
        ),
      );
      await Future<void>.delayed(const Duration(milliseconds: 300));
    });
    await tester.pumpAndSettle();

    expect(requests, 1);
    expect(sentName, 'fatura.pdf.exe');
    expect(find.text('Yüksek Risk'), findsOneWidget);
    expect(find.text('Yalnızca dosya paylaşılabilir.'), findsNothing);

    await tester.pumpWidget(const SizedBox());
    expect(share.disposed, isTrue);
  });
}
