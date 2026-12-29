import 'api/client.dart';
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

  bool get risky => level?.risky ?? false;
}

/// Tek bir klasör taraması. Klasörün cihazdaki tam yolu değil, adı ve [folderId] saklanır.
class FolderRecord {
  const FolderRecord({
    required this.name,
    required this.scannedAt,
    required this.total,
    required this.files,
    this.folderId,
    this.duration,
    this.truncated = false,
    this.unreadable = 0,
  });

  factory FolderRecord.fromJson(Map<String, dynamic> json) => FolderRecord(
    name: json['name'] as String,
    scannedAt: DateTime.parse(json['scanned_at'] as String),
    folderId: json['folder_id'] as String?,
    total: (json['total'] as num).toInt(),
    duration: switch (json['duration_s']) {
      final num s => Duration(seconds: s.round()),
      _ => null,
    },
    truncated: json['truncated'] as bool? ?? false,
    unreadable: (json['unreadable'] as num? ?? 0).toInt(),
    files: [
      for (final f in json['files'] as List<dynamic>)
        FolderEntry.fromJson(f as Map<String, dynamic>),
    ],
  );

  Map<String, dynamic> toJson() => {
    'name': name,
    'folder_id': folderId,
    'scanned_at': scannedAt.toIso8601String(),
    'total': total,
    'duration_s': duration?.inSeconds,
    'truncated': truncated,
    'unreadable': unreadable,
    'files': [for (final f in files) f.toJson()],
  };

  final String name;

  /// Aynı klasörün taramalarını eşleştirir (bkz. `folderIdOf`). Eski kayıtlarda yoktur.
  final String? folderId;
  final DateTime scannedAt;

  /// Klasörde taranması istenen dosya sayısı; tarama durdurulduysa [files] daha kısadır.
  final int total;

  /// En riskli dosya en üstte.
  final List<FolderEntry> files;

  /// Eski kayıtlarda yoktur.
  final Duration? duration;

  /// Klasörde dosya sınırından fazla dosya vardı; kalanlar taranmadı.
  final bool truncated;

  /// Erişim izni olmadığı için taranamayan öğe sayısı.
  final int unreadable;

  /// [paths] dışındaki dosyalar; karantinaya alınanları özetten çıkarmak için.
  FolderRecord without(Set<String> paths) {
    final rest = [
      for (final f in files)
        if (!paths.contains(f.path)) f,
    ];
    return FolderRecord(
      name: name,
      folderId: folderId,
      scannedAt: scannedAt,
      total: total - (files.length - rest.length),
      files: rest,
      duration: duration,
      truncated: truncated,
      unreadable: unreadable,
    );
  }

  bool get complete => files.length >= total;
  int get errorCount => files.where((f) => f.level == null).length;
  int count(RiskLevel level) => files.where((f) => f.level == level).length;
}

/// Auto Watch'ın incelediği bir indirme.
class DownloadRecord {
  const DownloadRecord({required this.fileName, this.result});

  factory DownloadRecord.fromJson(Map<String, dynamic> json) {
    final result = json['result'] as Map<String, dynamic>?;
    return DownloadRecord(
      fileName: json['file_name'] as String? ?? '',
      result: result == null ? null : AnalysisResult.fromJson(result),
    );
  }

  final String fileName;

  /// Boşsa dosya incelenememiştir; güvenli sayılmaz.
  final AnalysisResult? result;
}

/// Sunucudaki kayıt türleri; adlar istekte aynen kullanılır.
enum HistoryKind { scan, folder, download }

class HistoryRecord {
  const HistoryRecord({
    required this.id,
    required this.createdAt,
    required this.entry,
  });

  final int id;
  final DateTime createdAt;

  /// [AnalysisResult], [FolderRecord] veya [DownloadRecord].
  final Object entry;
}

/// Giriş yapan kullanıcının geçmişi.
///
/// Kayıtlar sunucuda, hesaba bağlı saklanır; cihazda tutulmaz. Dosyanın kendisi veya
/// cihazdaki tam yolu kaydedilmez. İndirme kayıtlarını sunucu ekler.
class HistoryStore {
  const HistoryStore(this.createApi);

  final RansomAwareApi Function() createApi;

  /// En yeni kayıt baştadır.
  Future<List<HistoryRecord>> load(Set<HistoryKind> kinds) => _call(
    (api) async => [
      for (final item in await api.history(kinds.map((k) => k.name)))
        ?_parse(item),
    ],
  );

  Future<void> add(AnalysisResult result) =>
      _call((api) => api.addHistory(HistoryKind.scan.name, result.toJson()));

  Future<void> addFolder(FolderRecord record) =>
      _call((api) => api.addHistory(HistoryKind.folder.name, record.toJson()));

  Future<void> remove(HistoryRecord record) =>
      _call((api) => api.removeHistory(record.id));

  Future<void> clear(Set<HistoryKind> kinds) =>
      _call((api) => api.clearHistory(kinds.map((k) => k.name)));

  Future<T> _call<T>(Future<T> Function(RansomAwareApi api) run) async {
    final api = createApi();
    try {
      return await run(api);
    } finally {
      api.close();
    }
  }

  /// Bozuk veya eski biçimli tek bir kayıt, geçmişin tamamını okunamaz yapmaz.
  static HistoryRecord? _parse(Map<String, dynamic> item) {
    try {
      final record = item['record'] as Map<String, dynamic>;
      return HistoryRecord(
        id: item['id'] as int,
        createdAt: DateTime.parse(item['created_at'] as String),
        entry: switch (HistoryKind.values.byName(item['kind'] as String)) {
          HistoryKind.scan => AnalysisResult.fromJson(record),
          HistoryKind.folder => FolderRecord.fromJson(record),
          HistoryKind.download => DownloadRecord.fromJson(record),
        },
      );
    } catch (_) {
      return null;
    }
  }
}
