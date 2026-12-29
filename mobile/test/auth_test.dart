import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ransomaware_mobile/api/models.dart';
import 'package:ransomaware_mobile/screens/auth_gate.dart';
import 'package:ransomaware_mobile/screens/home_screen.dart';
import 'package:ransomaware_mobile/screens/login_screen.dart';
import 'package:ransomaware_mobile/settings.dart';
import 'package:ransomaware_mobile/widgets/auto_watch_switch.dart';

import 'fake_server.dart';

class _MemoryStore extends SettingsStore {
  ServerSettings value = const ServerSettings(baseUrl: 'http://127.0.0.1:8000');

  @override
  Future<ServerSettings> load() async => value;

  @override
  Future<void> save(ServerSettings s) async => value = s;
}

void main() {
  late FakeServer server;
  late _MemoryStore store;
  setUp(() {
    server = FakeServer();
    store = _MemoryStore();
  });

  Future<void> start(WidgetTester tester, {bool autoWatch = false}) async {
    await tester.pumpWidget(
      MaterialApp(
        home: AuthGate(
          settingsStore: store,
          buildApi: server.api,
          showAutoWatch: autoWatch,
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  Future<void> login(WidgetTester tester, String name, String password) async {
    await tester.enterText(find.byType(TextField).first, name);
    await tester.enterText(find.byType(TextField).last, password);
    await tester.tap(find.widgetWithText(FilledButton, 'Giriş yap'));
    await tester.pumpAndSettle();
  }

  Future<void> logout(WidgetTester tester) async {
    await tester.tap(find.byTooltip('Hesap'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Çıkış yap'));
    await tester.pumpAndSettle();
  }

  testWidgets('wrong password stays on the login screen', (tester) async {
    await start(tester);
    expect(find.byType(HomeScreen), findsNothing);
    await login(tester, 'ayse', 'yanlis');
    expect(find.text('Kullanıcı adı veya parola yanlış.'), findsOneWidget);
    expect(store.value.session, isNull);
    expect(find.text('Ayarlar'), findsNothing);
    expect(find.text('Sunucu ayarları'), findsNothing);

    server.refusesHost = true;
    await login(tester, 'ayse', 'ayse-parola');
    expect(find.text('Sunucu ayarları'), findsOneWidget);
    server.refusesHost = false;

    // Adres yanlışsa giriş yapılamaz; ayarlara yalnızca o zaman buradan ulaşılır.
    server.down = true;
    await login(tester, 'ayse', 'ayse-parola');
    expect(find.textContaining('bağlanılamadı'), findsOneWidget);
    await tester.tap(find.text('Sunucu ayarları'));
    await tester.pumpAndSettle();
    expect(find.text('Sunucu adresi'), findsOneWidget);
  });

  testWidgets('creates an account and signs in', (tester) async {
    await start(tester);
    await tester.tap(find.text('Hesap oluşturun'));
    await tester.pumpAndSettle();
    Future<void> submit(String name, String password, String again) async {
      final fields = find.byType(TextField);
      await tester.enterText(fields.at(0), name);
      await tester.enterText(fields.at(1), password);
      await tester.enterText(fields.at(2), again);
      await tester.tap(find.widgetWithText(FilledButton, 'Hesap oluştur'));
      await tester.pumpAndSettle();
    }

    await submit('zehra', 'kisa', 'kisa');
    expect(find.text('Parola en az 8 karakter olmalı.'), findsOneWidget);
    await submit('zehra', 'uzun-parola', 'baska-parola');
    expect(find.text('Yazdığınız iki parola aynı değil.'), findsOneWidget);
    expect(server.requests, isEmpty);
    await submit('ayse', 'uzun-parola', 'uzun-parola');
    expect(find.textContaining('alınmış'), findsOneWidget);
    expect(server.users['ayse'], 'ayse-parola');

    await submit('zehra', 'uzun-parola', 'uzun-parola');
    expect(find.byType(HomeScreen), findsOneWidget);
    expect(store.value.session?.username, 'zehra');
  });

  testWidgets('switching forms clears the passwords', (tester) async {
    await start(tester);
    await tester.enterText(find.byType(TextField).first, 'zehra');
    await tester.enterText(find.byType(TextField).last, 'uzun-parola');
    await tester.tap(find.text('Hesap oluşturun'));
    await tester.pumpAndSettle();
    expect(find.text('zehra'), findsOneWidget);
    expect(find.text('uzun-parola'), findsNothing);
    await tester.tap(find.text('Giriş yapın'));
    await tester.pumpAndSettle();
    expect(find.text('Hesabınıza girin'), findsOneWidget);
  });

  testWidgets('changes the password from the account menu', (tester) async {
    await start(tester);
    await login(tester, 'ayse', 'ayse-parola');
    await tester.tap(find.byTooltip('Hesap'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Parolayı değiştir'));
    await tester.pumpAndSettle();
    Future<void> submit(String current, String next, String again) async {
      final fields = find.descendant(
        of: find.byType(AlertDialog),
        matching: find.byType(TextField),
      );
      await tester.enterText(fields.at(0), current);
      await tester.enterText(fields.at(1), next);
      await tester.enterText(fields.at(2), again);
      await tester.tap(find.widgetWithText(FilledButton, 'Parolayı değiştir'));
      await tester.pumpAndSettle();
    }

    await submit('ayse-parola', 'yepyeni-parola', 'farkli-parola');
    expect(find.text('Yazdığınız iki parola aynı değil.'), findsOneWidget);
    await submit('yanlis', 'yepyeni-parola', 'yepyeni-parola');
    expect(find.text('Şu anki parola yanlış.'), findsOneWidget);
    expect(find.byType(HomeScreen), findsOneWidget); // oturum kapanmadı

    await submit('ayse-parola', 'yepyeni-parola', 'yepyeni-parola');
    expect(find.byType(AlertDialog), findsNothing);
    expect(find.textContaining('Parolanız değişti'), findsOneWidget);
    expect(server.users['ayse'], 'yepyeni-parola');
  });

  testWidgets('each account sees only its own history', (tester) async {
    server.record('ayse', 'folder', {
      'name': 'ayse-klasoru',
      'scanned_at': '2026-12-29T10:00:00Z',
      'total': 0,
      'files': <Object>[],
    });
    await start(tester);
    await login(tester, 'ayse', 'ayse-parola');
    expect(store.value.session?.token, 'token-ayse');
    await tester.tap(find.byTooltip('Geçmiş'));
    await tester.pumpAndSettle();
    expect(find.text('ayse-klasoru'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();

    await logout(tester);
    expect(find.byType(LoginScreen), findsOneWidget);
    expect(store.value.session, isNull);
    expect(server.requests.last.url.path, '/v1/logout');

    await login(tester, 'mehmet', 'mehmet-parola');
    await tester.tap(find.byTooltip('Geçmiş'));
    await tester.pumpAndSettle();
    expect(find.text('ayse-klasoru'), findsNothing);
    expect(find.text('Henüz analiz yok'), findsOneWidget);
  });

  testWidgets('a saved session skips login until the server ends it', (
    tester,
  ) async {
    store.value = store.value.withSession(
      const Session(token: 'token-ayse', username: 'ayse'),
    );
    await start(tester);
    expect(find.byType(HomeScreen), findsOneWidget);

    server.sessionsValid = false;
    await tester.tap(find.byTooltip('Geçmiş'));
    await tester.pumpAndSettle();
    expect(find.byType(LoginScreen), findsOneWidget);
    expect(find.textContaining('Oturum sona erdi'), findsOneWidget);
    expect(store.value.session, isNull);
  });

  testWidgets('the session is not sent to another server', (tester) async {
    store.value = store.value.withSession(
      const Session(token: 'token-ayse', username: 'ayse'),
    );
    await start(tester);
    await tester.tap(find.byTooltip('Ayarlar'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).first, 'http://baska:8000');
    await tester.tap(find.text('Kaydet'));
    await tester.pumpAndSettle();
    expect(find.byType(LoginScreen), findsOneWidget);
    expect(
      server.requests.where(
        (r) => r.url.host == 'baska' && r.headers.containsKey('Authorization'),
      ),
      isEmpty,
    );
  });

  testWidgets('right-click scan still works after settings are saved', (
    tester,
  ) async {
    final dir = Directory.systemTemp.createTempSync('ra_ayar');
    addTearDown(() => dir.deleteSync(recursive: true));
    final file = File('${dir.path}/odev.txt')..writeAsStringSync('sentetik');
    const channel = MethodChannel('dev.ransomaware/share');
    String? waiting;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(channel, (
      call,
    ) async {
      final path = waiting;
      waiting = null;
      return path;
    });

    await start(tester);
    await login(tester, 'ayse', 'ayse-parola');
    await tester.tap(find.byTooltip('Ayarlar'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Kaydet'));
    await tester.pumpAndSettle();

    waiting = file.path;
    await tester.runAsync(() async {
      await tester.binding.defaultBinaryMessenger.handlePlatformMessage(
        channel.name,
        channel.codec.encodeMethodCall(const MethodCall('shared')),
        (_) {},
      );
      await Future<void>.delayed(const Duration(milliseconds: 400));
    });
    await tester.pumpAndSettle();
    expect(server.analyzed, ['odev.txt']);
  }, skip: !Platform.isWindows);

  testWidgets('Auto Watch turns green, and its history lists downloads', (
    tester,
  ) async {
    await start(tester, autoWatch: true);
    await login(tester, 'ayse', 'ayse-parola');
    Switch toggle() => tester.widget<Switch>(find.byType(Switch));
    expect(find.text('Auto Watch'), findsOneWidget);
    expect(toggle().value, isFalse);
    expect(toggle().inactiveTrackColor, AutoWatchSwitch.offColor);
    expect(toggle().activeTrackColor, AutoWatchSwitch.onColor);

    await tester.tap(find.byType(Switch));
    await tester.pumpAndSettle();
    expect(server.watching, isTrue);
    expect(toggle().value, isTrue);

    await tester.tap(find.byTooltip('İndirme geçmişi'));
    await tester.pumpAndSettle();
    expect(find.text('Henüz indirme kontrolü yok'), findsOneWidget);
    server.record('ayse', 'download', {
      'file_name': 'bozuk.exe',
      'result': null,
    });
    await tester.pump(
      const Duration(seconds: 4),
    ); // liste kendiliğinden yenilenir
    await tester.pumpAndSettle();
    expect(find.text('bozuk.exe'), findsOneWidget);
    expect(find.textContaining('İncelenemedi'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();

    // Sunucu kapanınca anahtar yeşil kalmaz ve basılamaz.
    server.down = true;
    await tester.pump(AutoWatchSwitch.refreshInterval);
    await tester.pumpAndSettle();
    expect(toggle().value, isFalse);
    expect(toggle().onChanged, isNull);
  });

  testWidgets('the app bar fits a narrow window', (tester) async {
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await start(tester, autoWatch: true);
    await login(tester, 'ayse', 'ayse-parola');
    for (final width in [360.0, 480.0, 600.0, 800.0]) {
      tester.view.physicalSize = Size(width, 640);
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull, reason: '$width');
    }
  });
}
