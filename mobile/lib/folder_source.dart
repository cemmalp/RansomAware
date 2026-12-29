import 'dart:io';

import 'package:flutter/services.dart';

import 'folder_scan.dart';

/// Android'in vermediği dosya; [message] kullanıcıya gösterilir.
class UnreadableFile implements Exception {
  const UnreadableFile(this.message);

  final String message;
}

/// Taranacak klasöre erişim: bilgisayarda dosya yolu, Android'de sistemin verdiği klasör izni.
abstract class FolderSource {
  const FolderSource();

  factory FolderSource.of(String path) =>
      AndroidFolder.handles(path) ? const AndroidFolder() : const LocalFolder();

  Future<FolderListing> list(String path);

  /// [use] içinde dosyanın okunabilir yolunu verir; geçici kopya varsa sonunda silinir.
  Future<T> read<T>(FolderFile file, Future<T> Function(String path) use);
}

class LocalFolder extends FolderSource {
  const LocalFolder();

  @override
  Future<FolderListing> list(String path) => listFolder(path);

  @override
  Future<T> read<T>(FolderFile file, Future<T> Function(String path) use) =>
      use(file.path);
}

/// Android'de seçilen klasör (`content://…`); dosyalar `FolderReader.kt` ile okunur.
class AndroidFolder extends FolderSource {
  const AndroidFolder();

  static const channel = MethodChannel('dev.ransomaware/folder');

  static bool handles(String path) => path.startsWith('content://');

  /// `…/tree/primary%3ADownload%2FFaturalar` -> `Faturalar`
  static String nameOf(String path) =>
      Uri.parse(path).pathSegments.last
          .split(RegExp('[/:]'))
          .lastWhere((part) => part.isNotEmpty, orElse: () => 'Klasör');

  @override
  Future<FolderListing> list(String path) async {
    final Map<String, Object?>? raw;
    try {
      raw = await channel.invokeMapMethod('list', {
        'uri': path,
        'maxFiles': 500,
      });
    } on PlatformException {
      return const FolderListing(files: [], unreadable: 1, truncated: false);
    }
    return FolderListing(
      files: [
        for (final f in (raw!['files']! as List).cast<Map<Object?, Object?>>())
          FolderFile(
            path: f['uri']! as String,
            relativePath: f['path']! as String,
            size: f['size']! as int,
          ),
      ],
      unreadable: raw['unreadable']! as int,
      truncated: raw['truncated']! as bool,
    );
  }

  @override
  Future<T> read<T>(
    FolderFile file,
    Future<T> Function(String path) use,
  ) async {
    final String copy;
    try {
      copy = (await channel.invokeMethod<String>('copy', {'uri': file.path}))!;
    } on PlatformException catch (e) {
      throw UnreadableFile(
        e.code == 'too_large' ? 'Dosya çok büyük.' : 'Dosya okunamadı.',
      );
    }
    try {
      return await use(copy);
    } finally {
      await File(copy).delete().then<void>((_) {}, onError: (_) {});
    }
  }
}
