import 'dart:io';

import 'package:flutter/services.dart';

/// Başka bir uygulamadan "Paylaş" veya sağ tık menüsüyle gelen dosya ya da klasör. Dosya açılmaz, yalnızca yolu tutulur.
class SharedFileEvent {
  const SharedFileEvent({
    required this.id,
    this.path,
    this.name,
    this.size = 0,
    this.error,
    this.isFolder = false,
  });

  final int id;
  final String? path;
  final String? name;
  final int size;

  /// Paylaşılan şey dosya değilse veya okunamadıysa kullanıcıya gösterilecek metin.
  final String? error;

  final bool isFolder;

  static SharedFileEvent? fromPlatform(Object? raw) {
    if (raw is! Map) return null;
    final id = raw['id'];
    if (id is! int) return null;
    final path = raw['path'];
    final name = raw['name'];
    final size = raw['size'];
    return SharedFileEvent(
      id: id,
      path: path is String ? path : null,
      name: name is String ? name : null,
      size: size is int ? size : 0,
      error: raw['error'] is String ? raw['error'] as String : null,
    );
  }
}

/// Paylaşılan dosyaların kaynağı. Testlerde sahtesi kullanılır.
abstract class ShareSource {
  factory ShareSource.forDevice() =>
      Platform.isWindows ? WindowsShareSource() : AndroidShareSource();

  void listen(void Function(SharedFileEvent event) onShared);
  void dispose();
}

const _channel = MethodChannel('dev.ransomaware/share');

/// Kanalı şu anda dinleyen kaynak. Ayar kaydedilince ana ekran yeniden kurulur ve eski
/// ekran yenisinden sonra kapanır; yeni ekranın dinleyicisini kaldırmamalıdır.
ShareSource? _listener;

void _attach(ShareSource source, Future<void> Function(MethodCall) handler) {
  _listener = source;
  _channel.setMethodCallHandler(handler);
}

void _detach(ShareSource source) {
  if (!identical(_listener, source)) return;
  _listener = null;
  _channel.setMethodCallHandler(null);
}

/// Android'deki "Paylaş → RansomAware" menüsü. Diğer platformlarda hiçbir şey yapmaz.
class AndroidShareSource implements ShareSource {
  final _seen = <int>{};

  @override
  void listen(void Function(SharedFileEvent event) onShared) {
    if (!Platform.isAndroid) return;
    void emit(Object? raw) {
      final event = SharedFileEvent.fromPlatform(raw);
      // Aynı paylaşım hem açılışta hem anlık bildirimle gelebilir; bir kez işlenir.
      if (event != null && _seen.add(event.id)) onShared(event);
    }

    _attach(this, (call) async {
      if (call.method == 'shared') emit(call.arguments);
    });
    _channel.invokeMethod<Object?>('takeShared').then(emit).catchError((_) {});
  }

  @override
  void dispose() => _detach(this);
}

/// Windows'ta sağ tık menüsündeki "RansomAware ile tara" (bkz. `context_menu.dart`).
///
/// Uygulama açıkken yeni pencere açılmaz; yol, açık pencereye iletilir. Giriş yapılmamışsa
/// yol bekler ve ana ekran açılınca taranır.
class WindowsShareSource implements ShareSource {
  var _nextId = 0;

  @override
  void listen(void Function(SharedFileEvent event) onShared) {
    Future<void> take() async {
      final path = await _channel.invokeMethod<String>('takeShared');
      if (path != null) onShared(await describe(path, _nextId++));
    }

    _attach(this, (call) async {
      if (call.method == 'shared') await take();
    });
    take().catchError((_) {});
  }

  static Future<SharedFileEvent> describe(String path, int id) async {
    try {
      switch (await FileSystemEntity.type(path)) {
        case FileSystemEntityType.directory:
          return SharedFileEvent(id: id, path: path, isFolder: true);
        case FileSystemEntityType.file:
          return SharedFileEvent(
            id: id,
            path: path,
            name: path.split(RegExp(r'[/\\]')).last,
            size: await File(path).length(),
          );
        default:
          return SharedFileEvent(id: id, error: 'Seçilen dosya bulunamadı.');
      }
    } on FileSystemException {
      return SharedFileEvent(id: id, error: 'Seçilen dosya okunamadı.');
    }
  }

  @override
  void dispose() => _detach(this);
}
