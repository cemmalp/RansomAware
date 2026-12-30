import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ransomaware_mobile/api/models.dart';
import 'package:ransomaware_mobile/quarantine.dart';
import 'package:ransomaware_mobile/screens/result_detail_screen.dart';

import 'api_test.dart' show sampleResult;

final _content = utf8.encode('MZ sentetik zararsız içerik');

AnalysisResult _result({String risk = 'yuksek_risk', List<int>? content}) =>
    AnalysisResult.fromJson({
      ...sampleResult(risk: risk),
      'sha256': sha256.convert(content ?? _content).toString(),
    });

Matcher _fails(String text) => throwsA(
  isA<QuarantineException>().having(
    (e) => e.message,
    'message',
    contains(text),
  ),
);

void main() {
  late Directory root;
  late QuarantineStore store;
  late File file;

  setUp(() {
    root = Directory.systemTemp.createTempSync('ra_quarantine');
    store = QuarantineStore(Directory('${root.path}/q'));
    file = File('${root.path}/fatura.pdf.exe')..writeAsBytesSync(_content);
  });
  tearDown(() => root.deleteSync(recursive: true));

  List<File> stored() => store.dir.existsSync()
      ? store.dir.listSync().whereType<File>().toList()
      : [];

  test('moves the file away and stores it unusable', () async {
    await store.add(file.path, _result());

    expect(file.existsSync(), isFalse);
    final data = stored().singleWhere((f) => f.path.endsWith('.qtn'));
    expect(data.readAsBytesSync().take(2), isNot(utf8.encode('MZ')));
    final item = (await store.list()).single;
    expect(item.fileName, 'fatura.pdf.exe');
    expect(item.level, RiskLevel.highRisk);
    expect(item.size, _content.length);
  });

  test('restores the same bytes and forgets the record', () async {
    final item = await store.add(file.path, _result());
    expect(await store.restore(item), file.absolute.path);
    expect(file.readAsBytesSync(), _content);
    expect(await store.list(), isEmpty);
    expect(stored(), isEmpty);
  });

  test('restore never overwrites another file', () async {
    final item = await store.add(file.path, _result());
    file.writeAsStringSync('yeni dosya');
    expect(await store.restore(item), endsWith('fatura.pdf (1).exe'));
    expect(file.readAsStringSync(), 'yeni dosya');
  });

  test('refuses a file that changed after the scan', () async {
    file.writeAsStringSync('başka içerik');
    await expectLater(store.add(file.path, _result()), _fails('değişmiş'));
    expect(file.readAsStringSync(), 'başka içerik');
    expect(stored(), isEmpty);
  });

  test('missing file gives a clear message', () async {
    file.deleteSync();
    await expectLater(store.add(file.path, _result()), _fails('yerinde yok'));
  });

  test('a damaged copy is not restored but kept', () async {
    final item = await store.add(file.path, _result());
    stored().singleWhere((f) => f.path.endsWith('.qtn')).writeAsStringSync('x');
    await expectLater(store.restore(item), _fails('bozulmuş'));
    expect(file.existsSync(), isFalse);
    expect(await store.list(), hasLength(1));
  });

  test('a broken record does not hide the others', () async {
    await store.add(file.path, _result());
    File('${store.dir.path}/bozuk.json').writeAsStringSync('{');
    File('${store.dir.path}/bozuk.qtn').writeAsStringSync('');
    expect(await store.list(), hasLength(1));
  });

  test('handles empty and large files', () async {
    for (final size in [0, 3 * 1024 * 1024 + 7]) {
      final bytes = List.generate(size, (i) => i % 256);
      file.writeAsBytesSync(bytes);
      final item = await store.add(file.path, _result(content: bytes));
      await store.restore(item);
      expect(file.readAsBytesSync(), bytes);
    }
  });

  test('a file open in another program stays in place', () async {
    final script =
        "\$f=[IO.File]::Open('${file.absolute.path.replaceAll('/', r'\')}','Open','Read','Read');"
        "Write-Output ok; Start-Sleep 60";
    final p = await Process.start('powershell', [
      '-NoProfile',
      '-Command',
      script,
    ]);
    await p.stdout.transform(utf8.decoder).firstWhere((s) => s.contains('ok'));
    await expectLater(store.add(file.path, _result()), _fails('taşınamadı'));
    p.kill();
    await p.exitCode;
    expect(file.readAsBytesSync(), _content);
    expect(stored(), isEmpty);
  }, testOn: 'windows');

  test('keeps the "downloaded from the internet" mark', () async {
    final zone = File('${file.path}:Zone.Identifier')
      ..writeAsStringSync('[ZoneTransfer]\r\nZoneId=3\r\n');
    final item = await store.add(file.path, _result());
    await store.restore(item);
    expect(zone.readAsStringSync(), contains('ZoneId=3'));
  }, testOn: 'windows');

  testWidgets('asks first, quarantines, then deletes from the list', (
    tester,
  ) async {
    Future<void> tap(Finder finder) async {
      await tester.runAsync(() async {
        await tester.tap(finder);
        await tester.pump();
        await Future<void>.delayed(const Duration(milliseconds: 300));
      });
      await tester.pumpAndSettle();
    }

    await tester.pumpWidget(
      MaterialApp(
        home: ResultDetailScreen(
          result: _result(),
          onDetailed: () async => _result(),
          filePath: file.path,
          quarantineStore: store,
        ),
      ),
    );
    await tap(find.text('Karantinaya al'));
    await tap(find.text('Vazgeç'));
    expect(file.existsSync(), isTrue);

    await tap(find.text('Karantinaya al'));
    await tap(find.text('Karantinaya al').last);
    expect(file.existsSync(), isFalse);
    expect(find.textContaining('Dosya karantinada'), findsOneWidget);
    expect(find.text('Ayrıntılı tara'), findsNothing);

    await tap(find.text('Karantinayı aç'));
    // Liste diskten okunur; geçiş bitince gerçek zamanda tamamlanır.
    await tester.runAsync(
      () => Future<void>.delayed(const Duration(milliseconds: 300)),
    );
    await tester.pumpAndSettle();
    expect(find.text('fatura.pdf.exe'), findsOneWidget);
    await tap(find.byTooltip('Kalıcı sil'));
    await tap(find.text('Kalıcı sil').last);
    expect(find.text('Karantinada dosya yok'), findsOneWidget);
    expect(stored(), isEmpty);
  });

  testWidgets('the button follows the file in and out of quarantine', (
    tester,
  ) async {
    Future<void> settle(Future<void> Function() action) async {
      await tester.runAsync(() async {
        await action();
        for (var i = 0; i < 4; i++) {
          await Future<void>.delayed(const Duration(milliseconds: 100));
          await tester.pump(const Duration(milliseconds: 400));
        }
      });
      await tester.pumpAndSettle();
    }

    Future<void> tap(Finder finder) => settle(() => tester.tap(finder));
    Future<void> show() => settle(
      () => tester.pumpWidget(
        MaterialApp(
          home: ResultDetailScreen(
            key: UniqueKey(),
            result: _result(),
            onDetailed: () async => _result(),
            filePath: file.path,
            quarantineStore: store,
          ),
        ),
      ),
    );
    Future<void> quarantine() async {
      await tap(find.text('Karantinaya al'));
      await tap(find.text('Karantinaya al').last);
      expect(find.text('Karantinayı aç'), findsOneWidget);
      expect(find.text('Karantinaya al'), findsNothing);
    }

    await show();
    await quarantine();

    // Ekran yeniden açılsa da dosyanın karantinada olduğu bilinir.
    await show();
    expect(find.text('Karantinayı aç'), findsOneWidget);

    await tap(find.text('Karantinayı aç'));
    await tap(find.byTooltip('Geri yükle'));
    await tap(find.text('Geri yükle').last);
    expect(file.existsSync(), isTrue);
    await tap(find.byTooltip('Back'));
    expect(find.text('Karantinaya al'), findsOneWidget);
    expect(find.text('Karantinayı aç'), findsNothing);
    expect(find.text('Ayrıntılı tara'), findsOneWidget);

    await quarantine();
    await tap(find.text('Karantinayı aç'));
    await tap(find.byTooltip('Kalıcı sil'));
    await tap(find.text('Kalıcı sil').last);
    await tap(find.byTooltip('Back'));
    expect(find.textContaining('kalıcı olarak silindi'), findsOneWidget);
    expect(find.text('Karantinayı aç'), findsNothing);
    expect(find.text('Karantinaya al'), findsNothing);
  });

  testWidgets('no button for safe files or history records', (tester) async {
    Future<void> show(AnalysisResult r, String? path) => tester.pumpWidget(
      MaterialApp(
        home: ResultDetailScreen(
          key: UniqueKey(),
          result: r,
          filePath: path,
          quarantineStore: store,
        ),
      ),
    );
    await show(_result(risk: 'guvenli'), file.path);
    expect(find.text('Karantinaya al'), findsNothing);
    await show(_result(), null);
    expect(find.text('Karantinaya al'), findsNothing);
  });
}
