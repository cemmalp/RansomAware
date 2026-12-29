import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ransomaware_mobile/api/client.dart';
import 'package:ransomaware_mobile/api/models.dart';
import 'package:ransomaware_mobile/folder_comparison.dart';
import 'package:ransomaware_mobile/folder_scan.dart';
import 'package:ransomaware_mobile/folder_summary.dart';
import 'package:ransomaware_mobile/history.dart';
import 'package:ransomaware_mobile/quarantine.dart';
import 'package:ransomaware_mobile/screens/folder_screen.dart';

import 'api_test.dart' show sampleResult;
import 'fake_server.dart';

FolderRecord _scan(
  Map<String, RiskLevel?> files, {
  int day = 1,
  String? id = 'k',
  bool truncated = false,
  int missing = 0,
}) => FolderRecord(
  name: 'klasor',
  folderId: id,
  scannedAt: DateTime(2026, 12, day),
  total: files.length + missing,
  truncated: truncated,
  files: [
    for (final e in files.entries) FolderEntry(path: e.key, level: e.value),
  ],
);

List<String> _paths(List<FolderEntry> files) => [for (final f in files) f.path];

const _safe = RiskLevel.safe;
const _high = RiskLevel.highRisk;

void main() {
  group('comparison', () {
    test('finds new, removed, newly risky and resolved files', () {
      final c = FolderComparison(
        _scan({'a': _safe, 'b': _high, 'c': _high, 'd': _safe, 'e': _high}),
        _scan({'a': _high, 'b': _safe, 'x': _high, 'y': _safe, 'e': _high}),
      );
      expect(_paths(c.added), ['x', 'y']);
      expect(_paths(c.newRisks), ['a', 'x']);
      expect(_paths(c.resolved), ['b', 'c']);
      expect(_paths(c.removed), ['c', 'd']);
      expect(
        c.title,
        '2 yeni dosya, 2 yeni risk, 2 risk giderildi, 2 dosya artık yok',
      );
      final same = _scan({'a': _high});
      expect(FolderComparison(same, same).title, 'Değişiklik yok');
    });

    test('a file that could not be checked is not resolved', () {
      final c = FolderComparison(_scan({'a': _high}), _scan({'a': null}));
      expect(c.resolved, isEmpty);
    });

    test('partial scans do not invent new or removed files', () {
      final stopped = FolderComparison(
        _scan({'a': _high, 'b': _safe}),
        _scan({'b': _safe}, missing: 1),
      );
      expect(stopped.title, 'Değişiklik yok');

      final cut = FolderComparison(
        _scan({'a': _safe, 'b': _safe}, truncated: true),
        _scan({'a': _high, 'c': _high}, truncated: true),
      );
      expect(cut.onlyShared, isTrue);
      expect(cut.title, '1 yeni risk');
    });

    test('compares with the latest complete scan of the same folder', () {
      final now = _scan({}, day: 9);
      final expected = _scan({}, day: 5);
      final found = FolderComparison.previousOf(now, [
        now,
        _scan({}, day: 8, id: 'baska'),
        _scan({}, day: 7, missing: 3),
        _scan({}, day: 6, id: null),
        expected,
        _scan({}, day: 2),
      ]);
      expect(found, same(expected));
      expect(FolderComparison.previousOf(_scan({}, id: null), [now]), isNull);
    });

    test('folder id hides the path and ignores its spelling', () {
      final dir = Directory.systemTemp.path;
      final id = folderIdOf(dir);
      expect(id, matches(RegExp(r'^[0-9a-f]{64}$')));
      expect(folderIdOf('$dir${Platform.pathSeparator}'), id);
      expect(folderIdOf('$dir/baska'), isNot(id));
      if (Platform.isWindows) {
        expect(folderIdOf(dir.toUpperCase().replaceAll(r'\', '/')), id);
      }
    });
  });

  test('summary follows the files that are left after quarantine', () {
    FolderSummary after(Map<String, RiskLevel?> files, Set<String> gone) =>
        FolderSummary(_scan(files).without(gone), quarantined: gone.length);

    final partly = after({'a': _high, 'b': _high, 'c': _safe}, {'a'});
    expect(partly.verdict, _high);
    final clean = after({'a': _high, 'c': _safe}, {'a'});
    expect(clean.verdict, _safe);
    expect(clean.reason, startsWith('Riskli dosyalar karantinada'));
    final empty = after({'a': _high}, {'a'});
    expect(empty.verdict, _safe);
    expect(empty.score, 100);
  });

  testWidgets('quarantines all risky files at once and compares scans', (
    tester,
  ) async {
    final root = Directory.systemTemp.createTempSync('ra_toplu');
    addTearDown(() => root.deleteSync(recursive: true));
    final dir = Directory('${root.path}/k')..createSync();
    File write(String name) =>
        File('${dir.path}/$name')..writeAsStringSync('sentetik $name');
    final risky = [write('zararli1.exe'), write('zararli2.exe')];
    write('a.txt');

    // Adı "zararli" ile başlayan dosyalar risklidir.
    RansomAwareApi api() => RansomAwareApi(
      baseUrl: Uri.parse('http://localhost:8000'),
      client: MockClient((req) async {
        final name = RegExp(r'filename="([^"]+)"')
            .firstMatch(req.body)!
            .group(1)!;
        final hash = '${sha256.convert(utf8.encode('sentetik $name'))}';
        return http.Response(
          jsonEncode({
            ...sampleResult(
              risk: name.startsWith('zararli') ? 'yuksek_risk' : 'guvenli',
            ),
            'file_name': name,
            'sha256': hash,
          }),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }),
    );
    final history = FakeServer().historyOf('ayse');
    final store = QuarantineStore(Directory('${root.path}/q'));

    Future<void> settle(Future<void> Function() action) async {
      await tester.runAsync(() async {
        await action();
        for (var i = 0; i < 6; i++) {
          await Future<void>.delayed(const Duration(milliseconds: 100));
          await tester.pump(const Duration(milliseconds: 400));
        }
      });
      await tester.pumpAndSettle();
    }

    Future<void> scan() async {
      await settle(
        () => tester.pumpWidget(
          MaterialApp(
            home: FolderScreen(
              key: UniqueKey(),
              path: dir.path,
              createApi: api,
              historyStore: history,
              quarantineStore: store,
            ),
          ),
        ),
      );
      await settle(() => tester.tap(find.text('Taramayı başlat')));
    }

    await scan();
    expect(find.text('Önceki tarama'), findsOneWidget); // ilk tarama
    expect(find.text('Bu klasörde tehlikeli dosya var'), findsOneWidget);

    // Vazgeçilirse hiçbir dosyaya dokunulmaz.
    final button = find.text('2 riskli dosyayı karantinaya al');
    await settle(() => tester.tap(button));
    expect(find.textContaining('2 Yüksek Risk'), findsOneWidget);
    await settle(() => tester.tap(find.text('Vazgeç')));
    expect(risky.every((f) => f.existsSync()), isTrue);

    // Taramadan sonra değişen dosya alınmaz, diğeri yine alınır.
    risky.first.writeAsStringSync('değişti');
    await settle(() => tester.tap(button));
    await settle(() => tester.tap(find.text('Hepsini karantinaya al')));
    expect(risky.map((f) => f.existsSync()), [true, false]);
    expect(find.textContaining('taramadan sonra değişmiş'), findsOneWidget);
    expect(find.text('Bu klasörde tehlikeli dosya var'), findsOneWidget);

    write('zararli1.exe');
    await settle(() => tester.tap(find.text('Riskli dosyayı karantinaya al')));
    await settle(() => tester.tap(find.text('Hepsini karantinaya al')));
    expect(risky.any((f) => f.existsSync()), isFalse);
    expect(find.text('Bu klasör güvenli görünüyor'), findsOneWidget);
    expect(find.textContaining('2 dosya karantinada'), findsOneWidget);
    expect(find.textContaining('değişmiş'), findsNothing);

    // Geri yüklenen dosya yeniden riskli sayılır.
    await tester.tap(find.text('Karantinayı aç'));
    await settle(() async {
      for (final item in await store.list()) {
        if (item.fileName == 'zararli2.exe') await store.restore(item);
      }
    });
    await settle(() => tester.pageBack());
    expect(find.text('Bu klasörde tehlikeli dosya var'), findsOneWidget);
    expect(find.textContaining('1 dosya karantinada'), findsOneWidget);

    write('zararli3.exe');
    await scan();
    expect(
      find.text(
        '1 yeni dosya, 1 yeni risk, 1 risk giderildi, 1 dosya artık yok',
      ),
      findsOneWidget,
    );
    await tester.ensureVisible(find.text('Yeni risk (1)'));
    await tester.tap(find.text('Yeni risk (1)'));
    await tester.pumpAndSettle();
    expect(find.text('zararli3.exe'), findsNWidgets(2));
  });
}
