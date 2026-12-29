import 'package:flutter_test/flutter_test.dart';
import 'package:ransomaware_mobile/api/models.dart';
import 'package:ransomaware_mobile/folder_summary.dart';
import 'package:ransomaware_mobile/history.dart';

FolderSummary _summary({
  int safe = 0,
  int uncertain = 0,
  int suspicious = 0,
  int high = 0,
  int failed = 0,
  int? total,
}) {
  final files = [
    for (final (level, n) in [
      (RiskLevel.highRisk, high),
      (RiskLevel.suspicious, suspicious),
      (null, failed),
      (RiskLevel.uncertain, uncertain),
      (RiskLevel.safe, safe),
    ])
      for (var i = 0; i < n; i++)
        FolderEntry(path: 'alt/$i.${level?.name ?? 'x'}', level: level),
  ];
  return FolderSummary(
    FolderRecord(
      name: 'klasor',
      scannedAt: DateTime(2026),
      total: total ?? files.length,
      files: files,
    ),
  );
}

void main() {
  test('mostly cleared folder is safe, mostly unknown folder is not', () {
    final cleared = _summary(safe: 200, uncertain: 300);
    expect(cleared.verdict, RiskLevel.safe);
    expect(cleared.score, 70);

    final unknown = _summary(safe: 50, uncertain: 450);
    expect(unknown.verdict, RiskLevel.uncertain);
    expect(unknown.score, 55);
  });

  test('a single risky file outweighs any number of safe files', () {
    expect(_summary(safe: 499, suspicious: 1).verdict, RiskLevel.suspicious);
    expect(_summary(safe: 499, suspicious: 1).score, 39);
    final worst = _summary(safe: 498, suspicious: 1, high: 1);
    expect(worst.verdict, RiskLevel.highRisk);
    expect(worst.score, 19);
    expect(worst.risky, hasLength(2));
    expect(_summary(high: 400).score, 1);
  });

  test('stopped, failed or empty scans are never called safe', () {
    expect(_summary(safe: 10, total: 500).verdict, RiskLevel.uncertain);
    expect(_summary(safe: 10, failed: 90).verdict, RiskLevel.uncertain);
    expect(_summary().verdict, RiskLevel.uncertain);
  });

  test('score always stays in the range of its verdict', () {
    for (var safe = 0; safe <= 60; safe++) {
      final s = _summary(safe: safe, uncertain: 60 - safe);
      expect(s.score >= 67, s.verdict == RiskLevel.safe);
      expect(s.score, inInclusiveRange(40, 100));
    }
  });

  test('groups uncertain files by type and keeps scan facts in history', () {
    final s = _summary(uncertain: 3, safe: 1);
    expect(s.uncertainTypes, [('.uncertain', 3)]);

    final copy = FolderRecord.fromJson(
      FolderRecord(
        name: 'a',
        scannedAt: DateTime(2026),
        total: 0,
        files: const [],
        duration: const Duration(seconds: 65),
        truncated: true,
        unreadable: 2,
      ).toJson(),
    );
    expect(copy.duration, const Duration(seconds: 65));
    expect(copy.truncated, isTrue);
    expect(copy.unreadable, 2);
  });
}
