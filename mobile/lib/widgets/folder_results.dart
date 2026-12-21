import 'package:flutter/material.dart';

import '../api/models.dart';
import 'result_view.dart';

/// Klasör sonucundaki risk seviyelerinin sayıları; canlı taramada ve geçmişte ortaktır.
class RiskSummary extends StatelessWidget {
  const RiskSummary({super.key, required this.count, required this.errorCount});

  static const order = [
    RiskLevel.highRisk,
    RiskLevel.suspicious,
    RiskLevel.uncertain,
    RiskLevel.safe,
  ];

  final int Function(RiskLevel level) count;
  final int errorCount;

  @override
  Widget build(BuildContext context) {
    return Wrap(
      spacing: 8,
      runSpacing: 8,
      children: [
        for (final level in order)
          Chip(
            avatar: Icon(
              RiskStyle.of(level).icon,
              color: Colors.white,
              size: 18,
            ),
            backgroundColor: RiskStyle.of(level).color,
            side: BorderSide.none,
            label: Text(
              '${level.label}: ${count(level)}',
              style: const TextStyle(color: Colors.white),
            ),
          ),
        if (errorCount > 0) Chip(label: Text('Taranamadı: $errorCount')),
      ],
    );
  }
}

/// Klasördeki tek bir dosyanın satırı. [level] yoksa dosya taranamamıştır.
class FolderFileTile extends StatelessWidget {
  const FolderFileTile({
    super.key,
    required this.path,
    this.level,
    this.error,
    this.onTap,
  });

  final String path;
  final RiskLevel? level;
  final String? error;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final level = this.level;
    final style = level == null ? null : RiskStyle.of(level);
    return ListTile(
      leading: Icon(
        style?.icon ?? Icons.error_outline,
        color: style?.color ?? Theme.of(context).hintColor,
      ),
      title: Text(path, maxLines: 1, overflow: TextOverflow.ellipsis),
      subtitle: Text(level?.label ?? error ?? 'Taranamadı'),
      onTap: onTap,
    );
  }
}
