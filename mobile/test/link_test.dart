import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:ransomaware_mobile/api/models.dart';
import 'package:ransomaware_mobile/history.dart';
import 'package:ransomaware_mobile/screens/home_screen.dart';

import 'api_test.dart' show sampleResult;
import 'fake_server.dart';

http.Response _reply(Object body, [int status = 200]) => http.Response.bytes(
  utf8.encode(jsonEncode(body)),
  status,
  headers: {'content-type': 'application/json'},
);

Future<void> _openLinks(WidgetTester tester, FakeServer server) async {
  await tester.pumpWidget(
    MaterialApp(
      home: HomeScreen(
        username: 'ayse',
        createApi: server.historyOf('ayse').createApi,
        onSettings: () {},
        onLogout: () {},
        showAutoWatch: false,
      ),
    ),
  );
  await tester.pumpAndSettle();
  await tester.tap(find.text('Link kontrol et'));
  await tester.pumpAndSettle();
}

Future<void> _check(WidgetTester tester, String url) async {
  await tester.enterText(find.byType(TextField), url);
  await tester.pump();
  final button = find.widgetWithText(FilledButton, 'Kontrol et');
  await tester.ensureVisible(button);
  await tester.tap(button);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('a file behind a link is judged and kept in the history', (
    tester,
  ) async {
    final server = FakeServer()
      ..linkReply = _reply({
        'host': 'kisa.link',
        'final_host': 'indir.example',
        'warnings': ['Bağlantı başka bir siteye yönlendiriyor: indir.example'],
        'analysis': sampleResult(),
      });
    await _openLinks(tester, server);
    expect(find.text('Sanal makine hazır.'), findsOneWidget);

    await _check(tester, ' https://kisa.link/a ');
    final sent = server.requests.whereType<http.Request>().lastWhere(
      (r) => r.url.path == '/v1/links' && r.method == 'POST',
    );
    expect(jsonDecode(sent.body), {
      'url': 'https://kisa.link/a',
      'mode': 'model',
    });
    expect(find.text('Site: indir.example'), findsOneWidget);
    expect(find.textContaining('başka bir siteye'), findsOneWidget);
    expect(find.text('Yüksek Risk'), findsOneWidget);
    expect(
      await server.historyOf('ayse').load({HistoryKind.scan}),
      hasLength(1),
    );
  });

  testWidgets('a web page gets no verdict', (tester) async {
    final server = FakeServer()
      ..linkReply = _reply({
        'host': 'a.example',
        'final_host': 'a.example',
        'warnings': <String>[],
        'analysis': null,
      });
    await _openLinks(tester, server);
    await _check(tester, 'a.example');
    expect(find.text('Dosya indirmiyor'), findsOneWidget);
    expect(find.textContaining('indirme linki değil'), findsOneWidget);
    for (final level in RiskLevel.values) {
      expect(find.text(level.label), findsNothing);
    }
    expect(await server.historyOf('ayse').load({HistoryKind.scan}), isEmpty);
  });

  testWidgets('a failed check shows the reason', (tester) async {
    final server = FakeServer()
      ..linkReply = _reply({'detail': 'Site bulunamadı.'}, 422);
    await _openLinks(tester, server);
    await _check(tester, 'yok.example');
    expect(find.text('Site bulunamadı.'), findsOneWidget);
  });

  testWidgets('machine state is followed, a missing machine is explained', (
    tester,
  ) async {
    final server = FakeServer()..linkMachine = 'starting';
    await _openLinks(tester, server);
    expect(find.textContaining('açılıyor'), findsOneWidget);
    server.linkMachine = 'ready';
    await tester.pump(const Duration(seconds: 4));
    await tester.pump();
    expect(find.text('Sanal makine hazır.'), findsOneWidget);

    await tester.pageBack();
    await tester.pumpAndSettle();
    server.linkMachine = null;
    await tester.tap(find.text('Link kontrol et'));
    await tester.pumpAndSettle();
    expect(find.textContaining('sanal makine yok'), findsOneWidget);
    expect(tester.widget<TextField>(find.byType(TextField)).enabled, isFalse);
  });
}
