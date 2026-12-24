import 'dart:io';

import 'package:flutter/services.dart';

/// Başka bir uygulamadan "Paylaş" ile gelen dosya. Dosya açılmaz, yalnızca yolu tutulur.
class SharedFileEvent {
  const SharedFileEvent({
    required this.id,
    this.path,
    this.name,
    this.size = 0,
    this.error,
  });

  final int id;
  final String? path;
  final String? name;
  final int size;

  /// Paylaşılan şey dosya değilse veya okunamadıysa kullanıcıya gösterilecek metin.
  final String? error;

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
  void listen(void Function(SharedFileEvent event) onShared);
  void dispose();
}

/// Android'deki "Paylaş → RansomAware" menüsü. Diğer platformlarda hiçbir şey yapmaz.
class AndroidShareSource implements ShareSource {
  static const _channel = MethodChannel('dev.ransomaware/share');
  final _seen = <int>{};

  @override
  void listen(void Function(SharedFileEvent event) onShared) {
    if (!Platform.isAndroid) return;
    void emit(Object? raw) {
      final event = SharedFileEvent.fromPlatform(raw);
      // Aynı paylaşım hem açılışta hem anlık bildirimle gelebilir; bir kez işlenir.
      if (event != null && _seen.add(event.id)) onShared(event);
    }

    _channel.setMethodCallHandler((call) async {
      if (call.method == 'shared') emit(call.arguments);
    });
    _channel.invokeMethod<Object?>('takeShared').then(emit).catchError((_) {});
  }

  @override
  void dispose() {
    if (Platform.isAndroid) _channel.setMethodCallHandler(null);
  }
}
