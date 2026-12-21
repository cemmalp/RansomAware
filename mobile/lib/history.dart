import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

import 'api/models.dart';

/// Taranmış klasördeki tek bir dosya.
///
/// Güvenli dosyaların yalnızca adı saklanır; gerekçesi ([result]) kayıtları gereksiz büyütür.
class FolderEntry {
  const FolderEntry({required this.path, this.level, this.error, this.result});

  factory FolderEntry.fromJson(Map<String, dynamic> json) {
    final level = json['risk_level'] as String?;
    final result = json['result'] as Map<String, dynamic>?;
    return FolderEntry(
      path: json['path'] as String? ?? '',
      level: level == null ? null : RiskLevel.parse(level),
      error: json['error'] as String?,
      result: result == null ? null : AnalysisResult.fromJson(result),
    );
  }

  Map<String, dynamic> toJson() => {
    'path': path,
    'risk_level': level?.wire,
    'error': error,
    'result': level == RiskLevel.safe ? null : result?.toJson(),
  };

  /// Seçilen klasörün içindeki yol.
  final String path;
  final RiskLevel? level;
  final String? error;
  final AnalysisResult? result;
}

/// Tek bir klasör taraması. Klasörün cihazdaki tam yolu değil, yalnızca adı saklanır.
class FolderRecord {
  const FolderRecord({
    required this.name,
    required this.scannedAt,
    required this.total,
    required this.files,
  });

  factory FolderRecord.fromJson(Map<String, dynamic> json) => FolderRecord(
    name: json['name'] as String,
    scannedAt: DateTime.parse(json['scanned_at'] as String),
    total: (json['total'] as num).toInt(),
    files: [
      for (final f in json['files'] as List<dynamic>)
        FolderEntry.fromJson(f as Map<String, dynamic>),
    ],
  );

  Map<String, dynamic> toJson() => {
    'name': name,
    'scanned_at': scannedAt.toIso8601String(),
    'total': total,
    'files': [for (final f in files) f.toJson()],
  };

  final String name;
  final DateTime scannedAt;

  /// Klasörde taranması istenen dosya sayısı; tarama durdurulduysa [files] daha kısadır.
  final int total;

  /// En riskli dosya en üstte.
  final List<FolderEntry> files;

  bool get complete => files.length >= total;
  int get errorCount => files.where((f) => f.level == null).length;
  int count(RiskLevel level) => files.where((f) => f.level == level).length;
}

/// Önceki analiz sonuçları.
///
/// Yalnızca sunucunun döndürdüğü sonuç cihazda saklanır; dosyanın kendisi veya
/// cihazdaki yolu kaydedilmez. En yeni kayıt baştadır.
class HistoryStore {
  const HistoryStore({this.maxEntries = 100, this.maxFolders = 10});

  static const _key = 'analysis_history';
  static const _folderKey = 'folder_history';

  final int maxEntries;
  final int maxFolders;

  Future<List<AnalysisResult>> load() async {
    final prefs = await SharedPreferences.getInstance();
    return [
      for (final raw in prefs.getStringList(_key) ?? const <String>[])
        ?_decode(raw, AnalysisResult.fromJson),
    ];
  }

  Future<List<FolderRecord>> loadFolders() async {
    final prefs = await SharedPreferences.getInstance();
    return [
      for (final raw in prefs.getStringList(_folderKey) ?? const <String>[])
        ?_decode(raw, FolderRecord.fromJson),
    ];
  }

  Future<void> addFolder(FolderRecord record) async {
    final records = [record, ...await loadFolders()];
    await _writeFolders(records.take(maxFolders));
  }

  Future<void> removeFolder(FolderRecord record) async {
    final records = await loadFolders();
    records.removeWhere(
      (r) => r.name == record.name && r.scannedAt == record.scannedAt,
    );
    await _writeFolders(records);
  }

  Future<void> _writeFolders(Iterable<FolderRecord> records) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setStringList(_folderKey, [
      for (final r in records) jsonEncode(r.toJson()),
    ]);
  }

  Future<void> add(AnalysisResult result) async {
    final entries = [result, ...await load()];
    await _write(entries.take(maxEntries));
  }

  Future<void> remove(AnalysisResult result) async {
    final entries = await load();
    final i = entries.indexWhere(
      (e) =>
          e.sha256 == result.sha256 &&
          e.analyzedAt == result.analyzedAt &&
          e.fileName == result.fileName,
    );
    if (i < 0) return;
    entries.removeAt(i);
    await _write(entries);
  }

  Future<void> clear() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_key);
    await prefs.remove(_folderKey);
  }

  Future<void> _write(Iterable<AnalysisResult> entries) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setStringList(_key, [
      for (final e in entries) jsonEncode(e.toJson()),
    ]);
  }

  /// Bozuk veya eski biçimli tek bir kayıt, geçmişin tamamını okunamaz yapmaz.
  static T? _decode<T>(String raw, T Function(Map<String, dynamic>) parse) {
    try {
      return parse(jsonDecode(raw) as Map<String, dynamic>);
    } catch (_) {
      return null;
    }
  }
}
