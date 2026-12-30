import 'package:flutter/material.dart';

/// Sohbet balonunun yanındaki yuvarlak simge: asistanda kapüşonlu figür, kullanıcıda
/// adının baş harfi.
class ChatAvatar extends StatelessWidget {
  const ChatAvatar.assistant({super.key}) : username = null;
  const ChatAvatar.user(String this.username, {super.key});

  final String? username;

  static const double size = 36;

  /// Türkçede "i" harfinin büyüğü "İ"dir; Dart'ın toUpperCase'i "I" verir.
  static String initialOf(String name) {
    final trimmed = name.trim();
    if (trimmed.isEmpty) return '?';
    final first = trimmed.characters.first;
    return first == 'i' ? 'İ' : first.toUpperCase();
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final name = username;
    return ExcludeSemantics(
      child: Container(
        width: size,
        height: size,
        alignment: Alignment.center,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          color: name == null
              ? scheme.surfaceContainerLowest
              : scheme.onSurface,
          border: name == null ? Border.all(color: scheme.outline) : null,
        ),
        child: name == null
            ? CustomPaint(
                size: const Size.square(26),
                painter: _HoodPainter(scheme.onSurface),
              )
            : Text(
                initialOf(name),
                textScaler:
                    TextScaler.noScaling, // harf yuvarlağın dışına taşmasın
                style: theme.textTheme.titleMedium?.copyWith(
                  color: scheme.surface,
                  height: 1,
                ),
              ),
      ),
    );
  }
}

/// Kapüşonlu figür; 24 birimlik karede, ortadan simetrik çizilir.
class _HoodPainter extends CustomPainter {
  const _HoodPainter(this.color);

  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.5
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round;
    // Kapüşonun sol yarısı ve ipi, yüz boşluğunun sol yarısı, sol omuz.
    final half = Path()
      ..moveTo(12, 2.2)
      ..cubicTo(8.4, 2.2, 5.5, 7, 5.5, 10.4)
      ..cubicTo(5.5, 13, 8, 15.6, 9.9, 16.4)
      ..lineTo(9.9, 18.4)
      ..moveTo(12, 6.7)
      ..cubicTo(9.4, 6.7, 8.2, 7.3, 8.2, 8.8)
      ..cubicTo(8.2, 11.4, 10, 14, 12, 14)
      ..moveTo(6, 14.2)
      ..cubicTo(3.6, 14.8, 2.9, 16.2, 2.5, 21);
    canvas.scale(size.width / 24, size.height / 24);
    canvas.drawPath(half, paint);
    canvas
      ..translate(24, 0)
      ..scale(-1, 1);
    canvas.drawPath(half, paint);
  }

  @override
  bool shouldRepaint(_HoodPainter old) => old.color != color;
}
