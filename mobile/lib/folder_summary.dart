import 'api/models.dart';
import 'history.dart';

/// Taranmış bir klasör hakkında tek karar, güvenlik puanı ve bunların nedeni.
///
/// Karar kuralı:
/// * Tek bir riskli dosya bile varsa klasör, en riskli dosyasının seviyesini alır.
/// * Riskli dosya yoksa ve dosyaların en az üçte biri güvenliyse klasör güvenli görünür.
/// * Güvenli dosyalar bundan azsa veya tarama yarıda kaldıysa karar verilmez.
class FolderSummary {
  FolderSummary(this.record, {this.quarantined = 0});

  /// 200 güvenli + 300 belirsiz: güvenli. 50 güvenli + 450 belirsiz: belirsiz.
  static const minSafeShare = 1 / 3;

  /// Karantinaya alınanlar çıkarılmış kayıt.
  final FolderRecord record;

  /// Taramadan sonra karantinaya alınan dosya sayısı.
  final int quarantined;

  int get _high => record.count(RiskLevel.highRisk);
  int get _suspicious => record.count(RiskLevel.suspicious);
  int get safe => record.count(RiskLevel.safe);
  int get uncertain => record.count(RiskLevel.uncertain);

  late final RiskLevel verdict = _high > 0
      ? RiskLevel.highRisk
      : _suspicious > 0
      ? RiskLevel.suspicious
      : record.complete &&
            (record.files.isEmpty
                ? quarantined > 0
                : safe / record.files.length >= minSafeShare)
      ? RiskLevel.safe
      : RiskLevel.uncertain;

  /// 1-100 arası; şüphe puanının tersine yüksek olması iyidir. Belirsiz dosya yarım sayılır.
  /// Puan her zaman kararın aralığında kalır, böylece sayı ile yazı çelişmez.
  late final int score = switch (verdict) {
    RiskLevel.highRisk => (19 - 3 * (_high - 1)).clamp(1, 19),
    RiskLevel.suspicious => (39 - 2 * (_suspicious - 1)).clamp(20, 39),
    RiskLevel.uncertain => _share.clamp(40, 66),
    RiskLevel.safe => _share.clamp(67, 100),
  };

  int get _share => record.files.isEmpty
      ? (quarantined > 0 ? 100 : 0)
      : (100 * (safe + uncertain / 2) / record.files.length).round();

  String get title => switch (verdict) {
    RiskLevel.highRisk => 'Bu klasörde tehlikeli dosya var',
    RiskLevel.suspicious => 'Bu klasörde şüpheli dosya var',
    RiskLevel.uncertain => 'Bu klasör için kesin karar verilemedi',
    RiskLevel.safe => 'Bu klasör güvenli görünüyor',
  };

  String get reason => switch (verdict) {
    RiskLevel.highRisk || RiskLevel.suspicious =>
      '${risky.length} dosya riskli bulundu. Diğer dosyaların temiz olması bunu değiştirmez. '
          'Bu dosyaları açmayın; önce aşağıdan inceleyin.',
    RiskLevel.safe when record.files.isEmpty =>
      'Riskli dosyalar karantinada; klasörde taranmış başka dosya kalmadı.',
    RiskLevel.safe when uncertain == 0 && quarantined > 0 =>
      'Riskli dosyalar karantinada. Kalan dosyalarda risk işareti bulunmadı.',
    RiskLevel.safe when uncertain == 0 =>
      'Taranan dosyaların hiçbirinde risk işareti bulunmadı.',
    RiskLevel.safe =>
      '$_noRisk. $uncertain dosya hakkında kesin karar verilemedi; '
          'kaynağını bilmediklerinizi açmayın.',
    RiskLevel.uncertain when !record.complete =>
      'Tarama yarıda kaldığı için klasörün tamamı hakkında bir şey söylenemez.',
    RiskLevel.uncertain =>
      '$_noRisk, ama dosyaların çoğu kesin olarak incelenemedi. '
          'Klasörün kaynağından emin değilseniz dosyaları açmayın.',
  };

  String get _noRisk => quarantined > 0
      ? 'Riskli dosyalar karantinada'
      : 'Riskli dosya bulunmadı';

  late final List<FolderEntry> risky = [
    for (final f in record.files)
      if (f.risky) f,
  ];

  /// Kesinleşmeyen dosyaların türleri; en kalabalık tür başta.
  late final List<(String, int)> uncertainTypes = () {
    final counts = <String, int>{};
    for (final f in record.files) {
      if (f.level != RiskLevel.uncertain) continue;
      final name = f.path.split(RegExp(r'[/\\]')).last;
      final dot = name.lastIndexOf('.');
      final type = dot > 0 ? name.substring(dot).toLowerCase() : 'uzantısız';
      counts[type] = (counts[type] ?? 0) + 1;
    }
    return [for (final e in counts.entries) (e.key, e.value)]
      ..sort((a, b) => b.$2.compareTo(a.$2));
  }();
}
