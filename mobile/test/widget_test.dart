import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ransomaware_mobile/pickers.dart';
import 'package:ransomaware_mobile/screens/home_screen.dart';
import 'package:ransomaware_mobile/share.dart';

import 'fake_server.dart';

class _FakeShare implements ShareSource {
  void Function(SharedFileEvent)? onShared;
  bool disposed = false;

  @override
  void listen(void Function(SharedFileEvent) cb) => onShared = cb;

  @override
  void dispose() => disposed = true;
}

HomeScreen _home(
  FakeServer server, {
  Future<PickedFile?> Function()? pickFile,
  ShareSource? shareSource,
}) => HomeScreen(
  username: 'ayse',
  createApi: server.historyOf('ayse').createApi,
  onSettings: () {},
  onLogout: () {},
  pickFile: pickFile ?? () async => null,
  shareSource: shareSource,
  showAutoWatch: false,
);

void main() {
  testWidgets('pick a file, analyze it and show the verdict', (tester) async {
    final dir = Directory.systemTemp.createTempSync('ra_widget');
    addTearDown(() => dir.deleteSync(recursive: true));
    final file = File('${dir.path}/fatura.pdf.exe')
      ..writeAsBytesSync(utf8.encode('sentetik'));

    final server = FakeServer();
    await tester.pumpWidget(
      MaterialApp(
        home: _home(
          server,
          pickFile: () async =>
              PickedFile(path: file.path, name: 'fatura.pdf.exe', size: 8),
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
    await tester.ensureVisible(analyze);
    await tester.runAsync(() async {
      await tester.tap(analyze);
      await Future<void>.delayed(const Duration(milliseconds: 300));
    });
    await tester.pumpAndSettle();

    expect(server.lastMode, 'model');
    expect(find.text('Yüksek Risk'), findsOneWidget);
    expect(find.text('Gölge kopya silme'), findsOneWidget);
    expect(find.textContaining('Açmayın'), findsOneWidget);

    // Sonuç geçmişe de kaydedilir.
    await tester.tap(find.byTooltip('Geçmiş'));
    await tester.pumpAndSettle();
    expect(find.text('fatura.pdf.exe'), findsOneWidget);
    expect(find.text('Yüksek Risk'), findsOneWidget);
  });

  testWidgets('a file shared from another app is scanned right away', (
    tester,
  ) async {
    final dir = Directory.systemTemp.createTempSync('ra_share');
    addTearDown(() => dir.deleteSync(recursive: true));
    final file = File('${dir.path}/fatura.pdf.exe')
      ..writeAsBytesSync(utf8.encode('sentetik'));

    final share = _FakeShare();
    final server = FakeServer();
    await tester.pumpWidget(
      MaterialApp(home: _home(server, shareSource: share)),
    );
    await tester.pumpAndSettle();

    // Bağlantı paylaşılırsa tarama yapılmaz, nedeni gösterilir.
    share.onShared!(
      const SharedFileEvent(id: 1, error: 'Yalnızca dosya paylaşılabilir.'),
    );
    await tester.pumpAndSettle();
    expect(find.text('Yalnızca dosya paylaşılabilir.'), findsOneWidget);
    expect(server.analyzed, isEmpty);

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

    expect(server.analyzed, ['fatura.pdf.exe']);
    expect(find.text('Yüksek Risk'), findsOneWidget);
    expect(find.text('Yalnızca dosya paylaşılabilir.'), findsNothing);

    await tester.pumpWidget(const SizedBox());
    expect(share.disposed, isTrue);
  });

  testWidgets('a folder from the right-click menu opens the folder scan', (
    tester,
  ) async {
    final dir = Directory.systemTemp.createTempSync('ra_klasor');
    addTearDown(() => dir.deleteSync(recursive: true));
    File('${dir.path}/a.txt').writeAsStringSync('sentetik');
    final share = _FakeShare();
    final server = FakeServer();
    await tester.pumpWidget(
      MaterialApp(home: _home(server, shareSource: share)),
    );
    await tester.pumpAndSettle();

    Future<void> send(SharedFileEvent event) async {
      await tester.runAsync(() async {
        share.onShared!(event);
        await tester.pump();
        await tester.pump(const Duration(seconds: 1));
        await Future<void>.delayed(const Duration(milliseconds: 300));
      });
      await tester.pumpAndSettle();
    }

    await send(SharedFileEvent(id: 1, path: dir.path, isFolder: true));
    expect(find.textContaining('1 dosya bulundu'), findsOneWidget);

    // Açık klasör taraması başka bir istekle yarıda kesilmez.
    await send(const SharedFileEvent(id: 2, path: 'x.exe', name: 'x.exe'));
    expect(find.textContaining('1 dosya bulundu'), findsOneWidget);
    expect(find.textContaining('klasör taramasını kapatın'), findsOneWidget);
    expect(server.analyzed, isEmpty);
  });
}
