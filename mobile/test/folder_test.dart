import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ransomaware_mobile/api/client.dart';
import 'package:ransomaware_mobile/api/models.dart';
import 'package:ransomaware_mobile/folder_scan.dart';
import 'package:ransomaware_mobile/folder_source.dart';
import 'package:ransomaware_mobile/history.dart';
import 'package:ransomaware_mobile/screens/folder_screen.dart';
import 'package:ransomaware_mobile/widgets/folder_results.dart';

import 'api_test.dart' show sampleResult;
import 'fake_server.dart';

/// Dosya adına göre sonuç döndüren sahte sunucu.
RansomAwareApi _api({int? failWith, bool offline = false}) => RansomAwareApi(
  baseUrl: Uri.parse('http://localhost:8000'),
  client: MockClient((req) async {
    if (offline) throw http.ClientException('refused');
    final name = RegExp(r'filename="([^"]+)"').firstMatch(req.body)!.group(1)!;
    if (failWith != null && name.startsWith('bozuk')) {
      return http.Response('{}', failWith);
    }
    final risk = name.startsWith('zararli') ? 'yuksek_risk' : 'guvenli';
    final detailed = req.url.queryParameters['mode'] == 'dual';
    return http.Response(
      jsonEncode({
        ...sampleResult(risk: risk),
        'file_name': name,
        if (detailed)
          'details': [
            {'label': 'Dosya türü', 'value': 'Metin dosyası'},
          ],
      }),
      200,
      headers: {'content-type': 'application/json; charset=utf-8'},
    );
  }),
);

void main() {
  late Directory dir;
  late HistoryStore history;

  setUp(() {
    history = FakeServer().historyOf('ayse');
    dir = Directory.systemTemp.createTempSync('ra_folder');
    Directory('${dir.path}/alt').createSync();
    for (final n in ['a.txt', 'bozuk.txt', 'alt/zararli.exe']) {
      File('${dir.path}/$n').writeAsStringSync('sentetik');
    }
  });
  tearDown(() => dir.deleteSync(recursive: true));

  test('an Android folder is read through temporary copies', () async {
    const uri = 'content://ornek/tree/primary%3ADownload%2FFaturalar';
    final copies = <String>[];
    final messenger =
        TestWidgetsFlutterBinding.ensureInitialized().defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(AndroidFolder.channel, (call) async {
      final args = call.arguments as Map<Object?, Object?>;
      if (call.method == 'list') {
        expect(args['uri'], uri);
        return {
          'files': [
            for (final path in ['zararli.exe', 'alt/a.txt', 'dev.iso'])
              {'uri': '$uri/document/$path', 'path': path, 'size': 8},
          ],
          'unreadable': 1,
          'truncated': false,
        };
      }
      if ('${args['uri']}'.endsWith('.iso')) {
        throw PlatformException(code: 'too_large');
      }
      final copy = '${dir.path}/kopya${copies.length}';
      File(copy).writeAsStringSync('sentetik');
      copies.add(copy);
      return copy;
    });
    addTearDown(
      () => messenger.setMockMethodCallHandler(AndroidFolder.channel, null),
    );

    expect(folderName(uri), 'Faturalar');
    expect(folderIdOf(uri), isNot(folderIdOf('$uri%2FEski')));
    final source = FolderSource.of(uri);
    final listing = await source.list(uri);
    expect(listing.unreadable, 1);

    final scanner = FolderScanner(
      api: _api(),
      files: listing.files,
      source: source,
    );
    await scanner.run();
    // Sunucuya geçici kopyanın değil, dosyanın kendi adı gönderilir.
    expect(scanner.sorted.first.result!.fileName, 'zararli.exe');
    expect(scanner.count(RiskLevel.safe), 1);
    expect(
      scanner.sorted.singleWhere((s) => s.error != null).error,
      'Dosya çok büyük.',
    );
    expect(copies, hasLength(2));
    expect(copies.where((c) => File(c).existsSync()), isEmpty);
  });

  test('lists sub folders and respects the limit', () async {
    final all = await listFolder(dir.path);
    expect(all.files.map((f) => f.name).toSet(), {
      'a.txt',
      'bozuk.txt',
      'zararli.exe',
    });
    expect(all.truncated, isFalse);
    expect(all.totalBytes, 24);

    final limited = await listFolder(dir.path, maxFiles: 2);
    expect(limited.files, hasLength(2));
    expect(limited.truncated, isTrue);
  });

  test('puts the riskiest first and keeps failed files visible', () async {
    final scanner = FolderScanner(
      api: _api(failWith: 500),
      files: (await listFolder(dir.path)).files,
    );
    await scanner.run();

    expect(scanner.sorted.map((s) => s.file.name), [
      'zararli.exe',
      'bozuk.txt',
      'a.txt',
    ]);
    expect(scanner.count(RiskLevel.safe), 1);
    expect(scanner.errorCount, 1);
  });

  test('stops when the server is unreachable', () async {
    final scanner = FolderScanner(
      api: _api(offline: true),
      files: (await listFolder(dir.path)).files,
    );
    await scanner.run();
    expect(scanner.fatalError, contains('bağlanılamadı'));
    expect(scanner.doneCount, 0);
  });

  testWidgets('asks first, scans, then opens a detailed scan', (tester) async {
    Future<void> settle(Future<void> Function() action) async {
      await tester.runAsync(() async {
        await action();
        await Future<void>.delayed(const Duration(milliseconds: 400));
      });
      await tester.pumpAndSettle();
    }

    await settle(
      () => tester.pumpWidget(
        MaterialApp(
          home: FolderScreen(
            path: dir.path,
            createApi: _api,
            historyStore: history,
          ),
        ),
      ),
    );
    expect(find.textContaining('3 dosya bulundu'), findsOneWidget);
    expect(find.textContaining('Yüksek Risk'), findsNothing);

    await settle(() => tester.tap(find.text('Taramayı başlat')));
    // Tarama bitince özet açılır.
    expect(find.text('Tarama özeti'), findsOneWidget);
    expect(find.text('Bu klasörde tehlikeli dosya var'), findsOneWidget);
    expect(find.text('Önce bunlara bakın'), findsOneWidget);
    final summary = tester.widget<RiskSummary>(find.byType(RiskSummary));
    expect(summary.count(RiskLevel.highRisk), 1);
    expect(summary.count(RiskLevel.safe), 2);

    await tester.tap(find.text('Bütün dosyaları göster'));
    await tester.pumpAndSettle();
    expect(find.text('Tarama bitti: 3 dosya'), findsOneWidget);
    expect(find.text('Özete dön'), findsOneWidget);

    await tester.tap(find.text('a.txt'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Ayrıntılı tara'));
    await tester.pumpAndSettle();
    await settle(() => tester.tap(find.text('Ayrıntılı tara')));
    expect(find.text('Metin dosyası'), findsOneWidget);

    final record =
        (await history.load({HistoryKind.folder})).single.entry as FolderRecord;
    expect(record.name, folderName(dir.path));
    expect(record.complete, isTrue);
    expect(record.files.first.path, endsWith('zararli.exe'));
    expect(record.files.first.result, isNotNull);
    expect(record.files.last.result, isNull); // güvenli dosyanın yalnızca adı
  });

  test('folder name never contains the full path', () {
    expect(folderName(r'D:\belgeler\odev'), 'odev');
    expect(folderName('/home/ali/odev/'), 'odev');
    expect(folderName('D:\\'), 'D:');
  });
}
