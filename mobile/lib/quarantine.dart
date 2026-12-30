import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:flutter/foundation.dart';

import 'api/models.dart';

/// Kullanıcıya gösterilebilecek karantina hatası.
class QuarantineException implements Exception {
  const QuarantineException(this.message);

  final String message;

  @override
  String toString() => message;
}

/// Karantinadaki tek bir dosyanın kaydı.
class QuarantineItem {
  const QuarantineItem({
    required this.id,
    required this.fileName,
    required this.originalPath,
    required this.sha256,
    required this.size,
    required this.level,
    required this.quarantinedAt,
    this.zoneIdentifier,
  });

  factory QuarantineItem.fromJson(String id, Map<String, dynamic> json) =>
      QuarantineItem(
        id: id,
        fileName: json['file_name'] as String,
        originalPath: json['original_path'] as String,
        sha256: json['sha256'] as String,
        size: (json['size'] as num).toInt(),
        level: RiskLevel.parse(json['risk_level'] as String),
        quarantinedAt: DateTime.parse(json['quarantined_at'] as String),
        zoneIdentifier: json['zone_identifier'] as String?,
      );

  Map<String, dynamic> toJson() => {
    'file_name': fileName,
    'original_path': originalPath,
    'sha256': sha256,
    'size': size,
    'risk_level': level.wire,
    'quarantined_at': quarantinedAt.toIso8601String(),
    'zone_identifier': zoneIdentifier,
  };

  final String id;
  final String fileName;
  final String originalPath;
  final String sha256;
  final int size;
  final RiskLevel level;
  final DateTime quarantinedAt;

  /// Windows'un "internetten indirildi" işareti (base64). Geri yüklemede korunmazsa
  /// SmartScreen dosyayı açarken uyarmaz.
  final String? zoneIdentifier;
}

/// Riskli dosyaları bu bilgisayarda açılamaz halde saklar.
///
/// Dosyanın baytları karıştırılarak uzantısı farklı bir dosyaya yazılır; böylece yanlışlıkla
/// çalıştırılamaz. Bu bir şifreleme değildir, amaç yalnızca dosyayı etkisiz kılmaktır.
/// Asıl dosya, kopyanın özeti doğrulanmadan silinmez.
///
/// Bir dosya karantinaya girince veya çıkınca dinleyenlere haber verir.
class QuarantineStore extends ChangeNotifier {
  QuarantineStore(this.dir);

  /// Yalnızca Windows'ta vardır: Android'de seçilen dosya zaten geçici bir kopyadır ve
  /// aslını taşımak mümkün değildir.
  static QuarantineStore? forDevice() {
    final base = Platform.isWindows
        ? Platform.environment['LOCALAPPDATA']
        : null;
    if (base == null || base.isEmpty) return null;
    return QuarantineStore(Directory('$base\\RansomAware\\quarantine'));
  }

  final Directory dir;

  static const _mask = 0xA5;

  File _data(String id) => File('${dir.path}${Platform.pathSeparator}$id.qtn');
  File _meta(String id) => File('${dir.path}${Platform.pathSeparator}$id.json');

  /// [result] ekranda gösterilen karardır; dosya taramadan sonra değiştiyse taşınmaz.
  Future<QuarantineItem> add(String path, AnalysisResult result) async {
    final source = File(path);
    if (await FileSystemEntity.type(path, followLinks: false) !=
        FileSystemEntityType.file) {
      throw const QuarantineException(
        'Dosya yerinde yok. Taşınmış, silinmiş veya zaten karantinaya alınmış olabilir.',
      );
    }
    final now = DateTime.now();
    final id =
        '${now.microsecondsSinceEpoch}-${result.sha256.substring(0, 12)}';
    final part = File('${_data(id).path}.part');
    try {
      await dir.create(recursive: true);
      final copied = await _maskedCopy(source, part);
      if (copied.sha256 != result.sha256.toLowerCase()) {
        throw const QuarantineException(
          'Dosya taramadan sonra değişmiş. Önce yeniden kontrol edin.',
        );
      }
      final item = QuarantineItem(
        id: id,
        fileName: path.split(RegExp(r'[/\\]')).last,
        originalPath: source.absolute.path,
        sha256: copied.sha256,
        size: copied.size,
        level: result.riskLevel,
        quarantinedAt: now,
        zoneIdentifier: await _readZone(path),
      );
      await _meta(id).writeAsString(jsonEncode(item.toJson()), flush: true);
      await part.rename(_data(id).path);
      try {
        await source.delete();
      } on FileSystemException {
        throw const QuarantineException(
          'Dosya taşınamadı. Açıksa kapatıp tekrar deneyin; bu klasörde silme izniniz '
          'olmayabilir.',
        );
      }
      notifyListeners();
      return item;
    } on QuarantineException {
      await _discard(id, part);
      rethrow;
    } on FileSystemException {
      await _discard(id, part);
      throw const QuarantineException(
        'Dosya karantinaya alınamadı. Dosyaya erişilemiyor veya diskte yer yok.',
      );
    }
  }

  /// En yeni üstte. Bozuk kayıtlar listeyi engellemez.
  Future<List<QuarantineItem>> list() async {
    if (!await dir.exists()) return [];
    final items = <QuarantineItem>[];
    await for (final entity in dir.list(followLinks: false)) {
      if (entity is! File || !entity.path.endsWith('.json')) continue;
      final name = entity.path.split(RegExp(r'[/\\]')).last;
      final id = name.substring(0, name.length - '.json'.length);
      if (!await _data(id).exists()) continue;
      try {
        final json = jsonDecode(await entity.readAsString());
        items.add(QuarantineItem.fromJson(id, json as Map<String, dynamic>));
      } catch (_) {
        continue;
      }
    }
    return items..sort((a, b) => b.quarantinedAt.compareTo(a.quarantinedAt));
  }

  /// [path] konumundan alınan dosya şu an karantinada mı? [id] biliniyorsa o kayda bakılır.
  Future<bool> holds(String path, String sha256, {String? id}) async {
    final items = await list();
    if (id != null) return items.any((i) => i.id == id);
    // Dosya yerindeyse karantinadaki eski bir kopyadır; bu dosya hâlâ açıktadır.
    if (await File(path).exists()) return false;
    final original = File(path).absolute.path;
    return items.any(
      (i) => i.originalPath == original && i.sha256 == sha256.toLowerCase(),
    );
  }

  /// Dosyayı eski yerine koyar ve yeni yolunu döndürür. Aynı adda dosya varsa üzerine yazmaz.
  Future<String> restore(QuarantineItem item) async {
    File? part;
    try {
      await File(item.originalPath).parent.create(recursive: true);
      final target = await _freePath(item.originalPath);
      part = File('$target.ra-part');
      final copied = await _maskedCopy(_data(item.id), part, hashOutput: true);
      if (copied.sha256 != item.sha256) {
        throw const QuarantineException(
          'Karantinadaki dosya bozulmuş, geri yüklenmedi.',
        );
      }
      await part.rename(target);
      await _writeZone(target, item.zoneIdentifier);
      await delete(item);
      return target;
    } on FileSystemException {
      await _tryDelete(part);
      throw const QuarantineException(
        'Dosya geri yüklenemedi. Eski klasörüne yazılamıyor olabilir.',
      );
    } on QuarantineException {
      await _tryDelete(part);
      rethrow;
    }
  }

  Future<void> delete(QuarantineItem item) async {
    try {
      final data = _data(item.id);
      if (await data.exists()) await data.delete();
    } on FileSystemException {
      throw const QuarantineException('Dosya karantinadan silinemedi.');
    }
    await _tryDelete(_meta(item.id));
    notifyListeners();
  }

  // ---------------------------------------------------------------- yardımcılar

  /// Baytları karıştırarak kopyalar. Özet her zaman asıl (karıştırılmamış) içeriğindir.
  Future<({String sha256, int size})> _maskedCopy(
    File from,
    File to, {
    bool hashOutput = false,
  }) async {
    final digest = _DigestSink();
    final hasher = sha256.startChunkedConversion(digest);
    final out = await to.open(mode: FileMode.writeOnly);
    var size = 0;
    try {
      await for (final chunk in from.openRead()) {
        final masked = Uint8List(chunk.length);
        for (var i = 0; i < chunk.length; i++) {
          masked[i] = chunk[i] ^ _mask;
        }
        hasher.add(hashOutput ? masked : chunk);
        await out.writeFrom(masked);
        size += chunk.length;
      }
      await out.flush();
    } finally {
      await out.close();
    }
    hasher.close();
    return (sha256: digest.value.toString(), size: size);
  }

  static Future<String> _freePath(String path) async {
    if (await FileSystemEntity.type(path, followLinks: false) ==
        FileSystemEntityType.notFound) {
      return path;
    }
    final slash = path.lastIndexOf(RegExp(r'[/\\]'));
    final dot = path.lastIndexOf('.');
    final cut = dot > slash + 1 ? dot : path.length;
    for (var n = 1; ; n++) {
      final candidate = '${path.substring(0, cut)} ($n)${path.substring(cut)}';
      if (await FileSystemEntity.type(candidate, followLinks: false) ==
          FileSystemEntityType.notFound) {
        return candidate;
      }
    }
  }

  static Future<String?> _readZone(String path) async {
    if (!Platform.isWindows) return null;
    try {
      return base64Encode(await File('$path:Zone.Identifier').readAsBytes());
    } on FileSystemException {
      return null; // işaret yok
    }
  }

  static Future<void> _writeZone(String path, String? zone) async {
    if (zone == null || !Platform.isWindows) return;
    try {
      await File('$path:Zone.Identifier').writeAsBytes(base64Decode(zone));
    } on FileSystemException {
      return; // NTFS olmayan diskte işaret yazılamaz
    }
  }

  Future<void> _discard(String id, File part) async {
    await _tryDelete(part);
    await _tryDelete(_data(id));
    await _tryDelete(_meta(id));
  }

  static Future<void> _tryDelete(File? file) async {
    try {
      if (file != null && await file.exists()) await file.delete();
    } on FileSystemException {
      return;
    }
  }
}

class _DigestSink implements Sink<Digest> {
  late Digest value;

  @override
  void add(Digest data) => value = data;

  @override
  void close() {}
}
