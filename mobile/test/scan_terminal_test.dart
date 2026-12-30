import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ransomaware_mobile/widgets/scan_terminal.dart';

void main() {
  late Directory dir;
  setUp(() => dir = Directory.systemTemp.createTempSync('ra_terminal'));
  tearDown(() => dir.deleteSync(recursive: true));

  String write(String name, List<int> bytes) =>
      (File('${dir.path}/$name')..writeAsBytesSync(bytes)).path;

  test('text keeps Turkish letters and drops empty lines', () async {
    final path = write(
      'not.txt',
      utf8.encode('Şifre çözüldü\r\n\r\nığüö\u202e'),
    );
    expect(await readForDisplay(path, 'not.txt'), ['Şifre çözüldü', 'ığüö.']);
  });

  test('a program is shown as characters and dots', () async {
    final path = write('a.exe', [
      0x4d, 0x5a, 0x90, 0, 3, ...List.filled(500, 0), 0xe9, 0xff, 0xfe, 0x41, //
    ]);
    final lines = await readForDisplay(path, 'a.exe');
    expect(lines.first, startsWith('MZ...'));
    expect(lines.every((l) => l.length <= 160), isTrue);
    expect(lines.where((l) => l.replaceAll('.', '').isEmpty), isEmpty);
  });

  test('only the beginning of a big file is read', () async {
    final path = write('b.txt', List.filled(1 << 20, 0x61));
    final lines = await readForDisplay(path, 'b.txt');
    expect(lines.join().length, 32 * 1024);
  });

  test('files that hold keys are never shown', () async {
    for (final name in ['.env', '.env.local', 'id_rsa', 'sunucu.PEM']) {
      final path = write(name, 'ANAHTAR=cok-gizli'.codeUnits);
      expect(
        (await readForDisplay(path, 'klasor\\$name')).join(),
        isNot(contains('cok-gizli')),
      );
    }
  });

  test('an unreadable file shows nothing', () async {
    expect(await readForDisplay('${dir.path}/yok.txt', 'yok.txt'), isEmpty);
  });

  testWidgets('steps advance and the newest line enters from the top', (
    tester,
  ) async {
    final path = write('not.txt', 'bir\niki\nuc\ndort\nbes\nalti'.codeUnits);
    await tester.runAsync(() async {
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: ScanTerminal(
              steps: const ['Okunuyor', 'Aranıyor'],
              path: path,
              name: 'not.txt',
            ),
          ),
        ),
      );
      await Future<void>.delayed(const Duration(milliseconds: 200));
    });
    await tester.pump();
    expect(find.text('[1/2] Okunuyor'), findsOneWidget);
    expect(find.text('> not.txt'), findsOneWidget);

    await tester.pump(const Duration(milliseconds: 200));
    expect(
      tester.getTopLeft(find.text('iki')).dy,
      lessThan(tester.getTopLeft(find.text('bir')).dy),
    );
    // Son adım, tarama ne kadar sürerse sürsün ekranda kalır.
    await tester.pump(const Duration(seconds: 5));
    expect(find.text('[2/2] Aranıyor'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });
}
