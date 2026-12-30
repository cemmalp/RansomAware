import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ransomaware_mobile/api/models.dart';
import 'package:ransomaware_mobile/history.dart';
import 'package:ransomaware_mobile/screens/history_screen.dart';

import 'api_test.dart' show sampleResult;
import 'fake_server.dart';

AnalysisResult _result(String name, {String risk = 'yuksek_risk'}) =>
    AnalysisResult.fromJson({...sampleResult(risk: risk), 'file_name': name});

void main() {
  late FakeServer server;
  late HistoryStore store;
  const all = {HistoryKind.scan, HistoryKind.folder};
  setUp(() {
    server = FakeServer();
    store = server.historyOf('ayse');
  });

  test('a stored result comes back unchanged', () async {
    final original = _result('a.exe');
    await store.add(original);

    final loaded = (await store.load(all)).single.entry as AnalysisResult;
    expect(loaded.toJson(), original.toJson());
    expect(loaded.riskLevel, RiskLevel.highRisk);
    expect(loaded.analyzedAt, DateTime.utc(2026, 12, 17, 10));
  });

  test('a corrupt entry does not hide the others', () async {
    await store.add(_result('ok.exe'));
    server.record('ayse', 'scan', {'bozuk': true});
    final records = await store.load(all);
    expect((records.single.entry as AnalysisResult).fileName, 'ok.exe');
  });

  testWidgets('folders are listed by date and open their files', (
    tester,
  ) async {
    await store.add(_result('eski.exe')); // 2026-12-17
    await store.addFolder(
      FolderRecord(
        name: 'odev',
        scannedAt: DateTime.utc(2026, 12, 21),
        total: 3,
        files: [
          FolderEntry(
            path: 'x.exe',
            level: RiskLevel.highRisk,
            result: _result('x.exe'),
          ),
          const FolderEntry(path: 'a.txt', level: RiskLevel.safe),
        ],
      ),
    );
    await tester.pumpWidget(MaterialApp(home: HistoryScreen(store: store)));
    await tester.pumpAndSettle();
    expect(
      tester.getTopLeft(find.text('odev')).dy,
      lessThan(tester.getTopLeft(find.text('eski.exe')).dy),
    );
    expect(
      find.textContaining('2 dosya · 1 Yüksek Risk · 1 Güvenli · yarıda kaldı'),
      findsOneWidget,
    );

    await tester.tap(find.text('odev'));
    await tester.pumpAndSettle();
    expect(find.text('2 / 3 (yarıda kaldı)'), findsOneWidget);
    await tester.tap(find.text('x.exe').first);
    await tester.pumpAndSettle();
    expect(find.text('Gölge kopya silme'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();
    await tester.pageBack();
    await tester.pumpAndSettle();

    await tester.tap(find.byTooltip('Kaydı sil').first);
    await tester.pumpAndSettle();
    expect(find.text('odev'), findsNothing);
    expect(find.text('eski.exe'), findsOneWidget);
  });

  testWidgets('past files and files in a past folder can be asked about', (
    tester,
  ) async {
    await store.add(_result('eski.exe'));
    await store.addFolder(
      FolderRecord(
        name: 'odev',
        scannedAt: DateTime.utc(2026, 12, 21),
        total: 1,
        files: [
          FolderEntry(
            path: 'x.exe',
            level: RiskLevel.highRisk,
            result: _result('x.exe'),
          ),
        ],
      ),
    );
    final asked = <String>[];
    await tester.pumpWidget(
      MaterialApp(
        home: HistoryScreen(store: store, onAsk: (r) => asked.add(r.fileName)),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('eski.exe'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Bu dosyayı sor'));
    await tester.pageBack();
    await tester.pumpAndSettle();

    await tester.tap(find.text('odev'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('x.exe').first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Bu dosyayı sor'));
    expect(asked, ['eski.exe', 'x.exe']);
  });

  testWidgets('a lost connection is shown and can be retried', (tester) async {
    await store.add(_result('a.exe'));
    server.down = true;
    await tester.pumpWidget(MaterialApp(home: HistoryScreen(store: store)));
    await tester.pumpAndSettle();
    expect(find.textContaining('bağlanılamadı'), findsOneWidget);
    expect(find.text('Henüz analiz yok'), findsNothing); // boş gibi gösterilmez

    server.down = false;
    await tester.tap(find.text('Tekrar dene'));
    await tester.pumpAndSettle();
    expect(find.text('a.exe'), findsOneWidget);
  });

  testWidgets('list opens details, removes one and clears all', (tester) async {
    for (final n in ['a.exe', 'b.exe', 'c.exe']) {
      await store.add(_result(n, risk: n == 'a.exe' ? 'guvenli' : 'supheli'));
    }
    await tester.pumpWidget(MaterialApp(home: HistoryScreen(store: store)));
    await tester.pumpAndSettle();
    expect(find.textContaining('Güvenli'), findsOneWidget);
    expect(find.textContaining('Şüpheli'), findsNWidgets(2));

    await tester.tap(find.text('c.exe'));
    await tester.pumpAndSettle();
    expect(find.text('Gölge kopya silme'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();

    await tester.tap(find.byTooltip('Kaydı sil').first);
    await tester.pumpAndSettle();
    expect(find.text('c.exe'), findsNothing);
    expect(find.text('b.exe'), findsOneWidget);

    await tester.tap(find.text('Tümünü sil'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Vazgeç'));
    await tester.pumpAndSettle();
    expect(await store.load(all), hasLength(2));

    await tester.tap(find.text('Tümünü sil'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Tümünü sil'));
    await tester.pumpAndSettle();
    expect(find.text('Henüz analiz yok'), findsOneWidget);
    expect(await store.load(all), isEmpty);
  });
}
