import 'history.dart';

/// Aynı klasörün iki taraması arasındaki farklar.
///
/// Dosyanın bir taramada bulunmaması, yalnızca o tarama klasörün tamamını gördüyse
/// "yeni" veya "silinmiş" sayılır.
class FolderComparison {
  FolderComparison(this.previous, this.current);

  final FolderRecord previous;
  final FolderRecord current;

  late final _before = {for (final f in previous.files) f.path: f};
  late final _now = {for (final f in current.files) f.path: f};

  /// Dosya sınırı aşıldıysa taramalar klasörün farklı parçalarını görmüş olabilir.
  bool get onlyShared => previous.truncated || current.truncated;

  late final List<FolderEntry> added = [
    if (!onlyShared && previous.complete)
      for (final f in current.files)
        if (!_before.containsKey(f.path)) f,
  ];

  late final List<FolderEntry> removed = [
    if (!onlyShared && current.complete)
      for (final f in previous.files)
        if (!_now.containsKey(f.path)) f,
  ];

  /// Önceki taramada olmayan veya o zaman riskli bulunmayan riskli dosyalar.
  late final List<FolderEntry> newRisks = [
    for (final f in current.files)
      if (f.risky && _isNewRisk(f)) f,
  ];

  /// Önceki taramada riskliyken artık riskli olmayan veya klasörde bulunmayan dosyalar.
  /// Bu kez incelenemeyen dosya giderilmiş sayılmaz.
  late final List<FolderEntry> resolved = [
    for (final f in previous.files)
      if (f.risky && _isResolved(f)) f,
  ];

  bool _isNewRisk(FolderEntry f) => switch (_before[f.path]) {
    final old? => !old.risky,
    null => !onlyShared && previous.complete,
  };

  bool _isResolved(FolderEntry f) => switch (_now[f.path]) {
    final now? => !now.risky && now.level != null,
    null => !onlyShared && current.complete,
  };

  /// "3 yeni dosya, 1 yeni risk" gibi.
  String get title {
    final parts = [
      if (added.isNotEmpty) '${added.length} yeni dosya',
      if (newRisks.isNotEmpty) '${newRisks.length} yeni risk',
      if (resolved.isNotEmpty) '${resolved.length} risk giderildi',
      if (removed.isNotEmpty) '${removed.length} dosya artık yok',
    ];
    return parts.isEmpty ? 'Değişiklik yok' : parts.join(', ');
  }

  /// [current] ile aynı klasörün ondan önceki son tam taraması.
  static FolderRecord? previousOf(
    FolderRecord current,
    Iterable<FolderRecord> records,
  ) {
    FolderRecord? best;
    for (final r in records) {
      if (current.folderId == null || r.folderId != current.folderId) continue;
      if (!r.complete || !r.scannedAt.isBefore(current.scannedAt)) continue;
      if (best == null || r.scannedAt.isAfter(best.scannedAt)) best = r;
    }
    return best;
  }
}
