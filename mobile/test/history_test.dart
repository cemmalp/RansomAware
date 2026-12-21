import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ransomaware_mobile/api/models.dart';
import 'package:ransomaware_mobile/history.dart';
import 'package:ransomaware_mobile/screens/history_screen.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api_test.dart' show sampleResult;

AnalysisResult _result(String name, {String risk = 'yuksek_risk'}) =>
    AnalysisResult.fromJson({...sampleResult(risk: risk), 'file_name': name});

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  test('a stored result comes back unchanged', () async {
    const store = HistoryStore();
    final original = _result('a.exe');
    await store.add(original);

    final loaded = (await store.load()).single;
    expect(loaded.toJson(), original.toJson());
    expect(loaded.riskLevel, RiskLevel.highRisk);
    expect(loaded.analyzedAt, DateTime.utc(2026, 12, 17, 10));
  });

  test('newest is first and the oldest is dropped at the limit', () async {
    const store = HistoryStore(maxEntries: 2);
    for (final n in ['1.exe', '2.exe', '3.exe']) {
      await store.add(_result(n));
    }
    expect((await store.load()).map((e) => e.fileName), ['3.exe', '2.exe']);
  });

  test('a corrupt entry does not hide the others', () async {
    SharedPreferences.setMockInitialValues({
      'analysis_history': ['{bozuk', jsonEncode(_result('ok.exe').toJson())],
    });
    final entries = await const HistoryStore().load();
    expect(entries.single.fileName, 'ok.exe');
  });

  testWidgets('folders are listed by date and open their files', (
    tester,
  ) async {
    const store = HistoryStore();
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
    await tester.pumpWidget(
      const MaterialApp(home: HistoryScreen(store: store)),
    );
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
    expect(find.text('Tarama yarıda kaldı: 2 / 3'), findsOneWidget);
    await tester.tap(find.text('x.exe'));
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

  test('only the newest folder scans are kept', () async {
    const store = HistoryStore(maxFolders: 2);
    for (var i = 1; i <= 3; i++) {
      await store.addFolder(
        FolderRecord(
          name: '$i',
          scannedAt: DateTime.utc(2026, 1, i),
          total: 0,
          files: const [],
        ),
      );
    }
    expect((await store.loadFolders()).map((r) => r.name), ['3', '2']);
    await store.clear();
    expect(await store.loadFolders(), isEmpty);
  });

  testWidgets('list opens details, removes one and clears all', (tester) async {
    const store = HistoryStore();
    for (final n in ['a.exe', 'b.exe', 'c.exe']) {
      await store.add(_result(n, risk: n == 'a.exe' ? 'guvenli' : 'supheli'));
    }
    await tester.pumpWidget(
      const MaterialApp(home: HistoryScreen(store: store)),
    );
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

    await tester.tap(find.byTooltip('Tümünü sil'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Vazgeç'));
    await tester.pumpAndSettle();
    expect(await store.load(), hasLength(2));

    await tester.tap(find.byTooltip('Tümünü sil'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Tümünü sil'));
    await tester.pumpAndSettle();
    expect(find.text('Henüz analiz yok'), findsOneWidget);
    expect(await store.load(), isEmpty);
  });
}
