import 'dart:math' as math;

import 'package:flutter/material.dart';

/// 1-100 arası şüphe puanını dolan bir halka içinde gösterir; renkli sonuç kartı için beyazdır.
class ScoreRing extends StatelessWidget {
  const ScoreRing({super.key, required this.score, this.size = 84});

  final int score;
  final double size;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: 'Şüphe puanı 100 üzerinden $score',
      excludeSemantics: true,
      child: TweenAnimationBuilder<double>(
        tween: Tween(begin: 0, end: score.toDouble()),
        duration: const Duration(milliseconds: 900),
        curve: Curves.easeOutCubic,
        builder: (context, value, _) => CustomPaint(
          painter: _RingPainter(value / 100),
          child: SizedBox.square(
            dimension: size,
            child: Center(
              child: Text(
                '${value.round()}',
                textScaler: TextScaler.noScaling, // halkadan taşmasın
                style: TextStyle(
                  color: Colors.white,
                  fontSize: size * 0.36,
                  fontWeight: FontWeight.bold,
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
  const _RingPainter(this.fraction);

  final double fraction;

  @override
  void paint(Canvas canvas, Size size) {
    final width = size.width * 0.1;
    final rect = (Offset.zero & size).deflate(width / 2);
    final paint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = width
      ..strokeCap = StrokeCap.round
      ..color = Colors.white30;
    canvas.drawArc(rect, 0, 2 * math.pi, false, paint);
    canvas.drawArc(
      rect,
      -math.pi / 2,
      2 * math.pi * fraction,
      false,
      paint..color = Colors.white,
    );
  }

  @override
  bool shouldRepaint(_RingPainter old) => old.fraction != fraction;
}
