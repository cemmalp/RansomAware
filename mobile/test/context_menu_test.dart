import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ransomaware_mobile/context_menu.dart';
import 'package:ransomaware_mobile/share.dart';
import 'package:ransomaware_mobile/widgets/context_menu_switch.dart';

/// Bellekte tutulan sahte kayıt defteri; gerçek `reg.exe` çağrılmaz.
class _Registry {
  final values = <String, Map<String, String>>{};
  bool denied = false;

  Future<ProcessResult> run(String exe, List<String> args) async {
    expect(exe.toLowerCase(), endsWith(r'\system32\reg.exe'));
    final [action, key, ...rest] = args;
    ProcessResult done(int code, [String out = '']) =>
        ProcessResult(0, code, out, '');
    switch (action) {
      case 'query':
        final found = values.keys.any((k) => k.startsWith(key));
        return done(found ? 0 : 1, values[key]?[''] ?? '');
      case 'add':
        if (denied) return done(1);
        final name = rest.contains('/v') ? rest[rest.indexOf('/v') + 1] : '';
        (values[key] ??= {})[name] = rest[rest.indexOf('/d') + 1];
        return done(0);
      default:
        values.removeWhere((k, _) => k.startsWith(key));
        return done(0);
    }
  }
}

void main() {
  late _Registry registry;
  late ContextMenu menu;
  setUp(() {
    registry = _Registry();
    menu = ContextMenu(executable: r'C:\RA dizin\ra.exe', run: registry.run);
  });

  test('adds file and folder entries and removes every trace', () async {
    expect(await menu.isEnabled(), isFalse);
    await menu.setEnabled(true);
    expect(await menu.isEnabled(), isTrue);
    expect(registry.values, hasLength(4));
    for (final key in ContextMenu.keys) {
      expect(registry.values[key]![''], 'RansomAware ile tara');
      expect(
        registry.values['$key\\command']![''],
        r'"C:\RA dizin\ra.exe" --scan "%1"',
      );
    }

    // Uygulama başka yere taşındıysa eski kayıt "açık" sayılmaz.
    final moved = ContextMenu(executable: r'D:\ra.exe', run: registry.run);
    expect(await moved.isEnabled(), isFalse);

    await menu.setEnabled(false);
    expect(registry.values, isEmpty);
    await menu.setEnabled(false); // zaten kapalıyken hata vermez
  });

  testWidgets('switch shows the real state after a failure', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: ContextMenuSwitch(menu: menu)),
      ),
    );
    await tester.pumpAndSettle();
    bool value() => tester.widget<Switch>(find.byType(Switch)).value;

    await tester.tap(find.byType(Switch));
    await tester.pumpAndSettle();
    expect(value(), isTrue);

    await tester.tap(find.byType(Switch));
    await tester.pumpAndSettle();
    expect(value(), isFalse);

    registry.denied = true;
    await tester.tap(find.byType(Switch));
    await tester.pumpAndSettle();
    expect(value(), isFalse);
    expect(find.text('Sağ tık menüsü eklenemedi.'), findsOneWidget);
  });

  test('describes files, folders and missing paths', () async {
    final dir = Directory.systemTemp.createTempSync('ra_sag_tik');
    addTearDown(() => dir.deleteSync(recursive: true));
    final file = File('${dir.path}${Platform.pathSeparator}ödev şablonu.txt')
      ..writeAsStringSync('abc');

    final event = await WindowsShareSource.describe(file.path, 1);
    expect(event.name, 'ödev şablonu.txt');
    expect(event.size, 3);
    expect(event.isFolder, isFalse);
    expect((await WindowsShareSource.describe(dir.path, 2)).isFolder, isTrue);
    expect(
      (await WindowsShareSource.describe('${dir.path}/yok', 3)).error,
      'Seçilen dosya bulunamadı.',
    );
  });
}
