import 'package:flutter/material.dart';

import '../api/models.dart';
import 'layout.dart';
import 'risk_style.dart';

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
    final theme = Theme.of(context);
    Widget cell(String label, int value, Color color) => Expanded(
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              '$value',
              style: theme.textTheme.headlineSmall?.copyWith(
                // Sıfır olan sayı dikkat çekmesin.
                color: value == 0 ? theme.hintColor : color,
              ),
            ),
            Text(
              label,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: theme.textTheme.bodySmall,
            ),
          ],
        ),
      ),
    );
    return Panel(
      child: Row(
        children: [
          for (final level in order)
            cell(level.label, count(level), RiskStyle.of(level).color(context)),
          if (errorCount > 0)
            cell('Taranamadı', errorCount, theme.colorScheme.onSurface),
        ],
      ),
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
    this.quarantined = false,
    this.onTap,
  });

  final String path;
  final RiskLevel? level;
  final String? error;
  final bool quarantined;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final level = this.level;
    return ListTile(
      title: Text(path, maxLines: 1, overflow: TextOverflow.ellipsis),
      subtitle: quarantined
          ? const Text('Karantinada')
          : level == null
          ? Text(error ?? 'Taranamadı')
          : null,
      trailing: level == null ? null : Tag.risk(context, level),
      onTap: onTap,
    );
  }
}
