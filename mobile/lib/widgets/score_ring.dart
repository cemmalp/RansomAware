import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../api/models.dart';

/// 1-100 arası puanı dolan bir halka içinde gösterir.
class ScoreRing extends StatelessWidget {
  const ScoreRing({
    super.key,
    required this.score,
    required this.color,
    this.size = 76,
    this.label = 'Şüphe puanı',
  });

  final int score;
  final Color color;
  final double size;

  /// Ekran okuyucuya puanın adı.
  final String label;

  @override
  Widget build(BuildContext context) {
    final track = Theme.of(context).colorScheme.surfaceContainerHighest;
    return Semantics(
      label: '$label 100 üzerinden $score',
      excludeSemantics: true,
      child: TweenAnimationBuilder<double>(
        tween: Tween(begin: 0, end: score.toDouble()),
        duration: const Duration(milliseconds: 700),
        curve: Curves.easeOutCubic,
        builder: (context, value, _) => CustomPaint(
          painter: _RingPainter(value / 100, color, track),
          child: SizedBox.square(
            dimension: size,
            child: Center(
              child: Text(
                '${value.round()}',
                textScaler: TextScaler.noScaling, // halkadan taşmasın
                style: TextStyle(
                  fontSize: size * 0.34,
                  fontWeight: FontWeight.w600,
                  height: 1,
                  fontFeatures: const [FontFeature.tabularFigures()],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _RingPainter extends CustomPainter {
  const _RingPainter(this.fraction, this.color, this.track);

  final double fraction;
  final Color color;
  final Color track;

  @override
  void paint(Canvas canvas, Size size) {
    final width = size.width * 0.085;
    final rect = (Offset.zero & size).deflate(width / 2);
    final paint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = width
      ..color = track;
    canvas.drawArc(rect, 0, 2 * math.pi, false, paint);
    canvas.drawArc(
      rect,
      -math.pi / 2,
      2 * math.pi * fraction,
      false,
      paint..color = color,
    );
  }

  @override
  bool shouldRepaint(_RingPainter old) =>
      old.fraction != fraction || old.color != color || old.track != track;
}

/// Puanın dört karar aralığından hangisine düştüğünü gösterir.
class ScoreScale extends StatelessWidget {
  const ScoreScale({super.key, required this.score, required this.color});

  final int score;
  final Color color;

  static const levels = [
    RiskLevel.safe,
    RiskLevel.uncertain,
    RiskLevel.suspicious,
    RiskLevel.highRisk,
  ];

  bool _holds(RiskLevel level) =>
      score >= level.minScore && score <= level.maxScore;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Semantics(
      label: 'Puan aralıkları',
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (final (i, level) in levels.indexed) ...[
            if (i > 0) const SizedBox(width: 4),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Container(
                    height: 4,
                    color: _holds(level)
                        ? color
                        : theme.colorScheme.surfaceContainerHighest,
                  ),
                  const SizedBox(height: 6),
                  Text(
                    '${level.label}\n${level.minScore}-${level.maxScore}',
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: _holds(level)
                          ? theme.colorScheme.onSurface
                          : theme.hintColor,
                    ),
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
}
