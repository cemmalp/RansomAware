import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:flutter/foundation.dart';

import 'api/client.dart';
import 'api/models.dart';
import 'folder_source.dart';

class FolderFile {
  const FolderFile({
    required this.path,
    required this.relativePath,
    required this.size,
  });

  final String path;
  final String relativePath;
  final int size;

  String get name => relativePath.split(Platform.pathSeparator).last;
}

class FolderListing {
  const FolderListing({
    required this.files,
    required this.unreadable,
    required this.truncated,
  });

  final List<FolderFile> files;

  /// Erişim izni olmayan klasör ve dosya sayısı; taranmış gibi gösterilmez.
  final int unreadable;
  final bool truncated;

  int get totalBytes => files.fold(0, (sum, f) => sum + f.size);
}

/// Klasördeki dosyaları alt klasörlerle birlikte listeler; içerikleri açılmaz.
/// Sonsuz döngüye girmemek için kısayol/bağlantı klasörleri izlenmez.
Future<FolderListing> listFolder(String root, {int maxFiles = 500}) async {
  final files = <FolderFile>[];
  final pending = [Directory(root)];
  var unreadable = 0;

  while (pending.isNotEmpty) {
    final dir = pending.removeLast();
    try {
      await for (final entity in dir.list(followLinks: false)) {
        if (entity is Directory) {
          pending.add(entity);
        } else if (entity is File) {
          if (files.length >= maxFiles) {
            return FolderListing(
              files: files,
              unreadable: unreadable,
              truncated: true,
            );
          }
          try {
            files.add(
              FolderFile(
                path: entity.path,
                relativePath: _relative(entity.path, root),
                size: await entity.length(),
              ),
            );
          } on FileSystemException {
            unreadable++;
          }
        }
      }
    } on FileSystemException {
      unreadable++;
    }
  }
  return FolderListing(files: files, unreadable: unreadable, truncated: false);
}

/// Tam yoldan klasör adı; sürücünün kendisi seçildiyse `D:` gibi.
String folderName(String path) {
  if (AndroidFolder.handles(path)) return AndroidFolder.nameOf(path);
  return path
      .split(RegExp(r'[/\\]'))
      .lastWhere((part) => part.isNotEmpty, orElse: () => path);
}

/// Klasörü sonraki taramalarda tanımak için bilgisayar adı ve tam yolun özeti.
/// Sunucuya yolun kendisi gönderilmez.
String folderIdOf(String path) {
  var normal = AndroidFolder.handles(path)
      ? path
      : Directory(path).absolute.path;
  if (Platform.isWindows) normal = normal.replaceAll('/', r'\').toLowerCase();
  while (normal.length > 1 && normal.endsWith(Platform.pathSeparator)) {
    normal = normal.substring(0, normal.length - 1);
  }
  return '${sha256.convert(utf8.encode('${Platform.localHostname}\n$normal'))}';
}

String _relative(String path, String root) {
  if (!path.startsWith(root)) return path;
  final rest = path.substring(root.length);
  return rest.startsWith(Platform.pathSeparator) ? rest.substring(1) : rest;
}

class ScannedFile {
  const ScannedFile(this.file, {this.result, this.error});

  final FolderFile file;
  final AnalysisResult? result;
  final String? error;
}

/// Klasördeki dosyaları sırayla sunucuya gönderir ve sonuçları toplar.
class FolderScanner extends ChangeNotifier {
  FolderScanner({
    required this.api,
    required this.files,
    this.source = const LocalFolder(),
    this.concurrency = 3,
  });

  final RansomAwareApi api;
  final List<FolderFile> files;
  final FolderSource source;

  final int concurrency;

  final List<ScannedFile> _done = [];
  int _next = 0;
  bool _cancelled = false;
  bool _disposed = false;

  bool running = false;

  /// Son okunmaya başlanan dosya ve bu cihazdaki okunabilir yolu.
  ({String path, String name})? reading;

  /// Sunucuya ulaşılamadığında taramayı durduran hata.
  String? fatalError;

  int get doneCount => _done.length;
  bool get cancelled => _cancelled;

  int count(RiskLevel level) =>
      _done.where((d) => d.result?.riskLevel == level).length;
  int get errorCount => _done.where((d) => d.error != null).length;

  /// En riskli sonuç en üstte; aynı seviyede dosya yoluna göre.
  List<ScannedFile> get sorted => [..._done]
    ..sort((a, b) {
      final byRisk = _rank(a).compareTo(_rank(b));
      return byRisk != 0
          ? byRisk
          : a.file.relativePath.compareTo(b.file.relativePath);
    });

  static int _rank(ScannedFile s) => switch (s.result?.riskLevel) {
    RiskLevel.highRisk => 0,
    RiskLevel.suspicious => 1,
    null => 2,
    RiskLevel.uncertain => 3,
    RiskLevel.safe => 4,
  };

  Future<void> run() async {
    running = true;
    _notify();
    await Future.wait([for (var i = 0; i < concurrency; i++) _worker()]);
    running = false;
    api.close();
    _notify();
  }

  void cancel() {
    _cancelled = true;
    _notify();
  }

  Future<void> _worker() async {
    while (!_cancelled && fatalError == null && _next < files.length) {
      final file = files[_next++];
      try {
        final result = await source.read(file, (path) {
          reading = (path: path, name: file.relativePath);
          _notify();
          return api.analyzeFile(
            path,
            fileName: file.name,
            mode: AnalysisMode.model,
          );
        });
        _done.add(ScannedFile(file, result: result));
      } on ApiException catch (e) {
        // Bağlantı ve yetki hatası her dosyada tekrarlanır; taramayı durdurur.
        if (e.statusCode == null || e.statusCode == 401) {
          fatalError = e.message;
        } else {
          _done.add(ScannedFile(file, error: e.message));
        }
      } on UnreadableFile catch (e) {
        _done.add(ScannedFile(file, error: e.message));
      } on FileSystemException {
        _done.add(ScannedFile(file, error: 'Dosya okunamadı.'));
      } catch (_) {
        _done.add(ScannedFile(file, error: 'Sonuç alınamadı.'));
      }
      _notify();
    }
  }

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _cancelled = true;
    super.dispose();
  }
}
