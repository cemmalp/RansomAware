import 'package:flutter/material.dart';

/// Üzerinde soldan sağa piksel kaplumbağa yürüyen ilerleme çubuğu.
///
/// [value] verilmezse (süre belli değilse) kaplumbağa baştan sona tekrar tekrar yürür.
/// Cihazda animasyonlar kapalıysa bacaklar oynamaz.
class TurtleProgress extends StatefulWidget {
  const TurtleProgress({super.key, this.value, this.walking = true});

  final double? value;
  final bool walking;

  @override
  State<TurtleProgress> createState() => _TurtleProgressState();
}

class _TurtleProgressState extends State<TurtleProgress>
    with SingleTickerProviderStateMixin {
  static const _stepsPerCrossing = 8;

  late final _controller = AnimationController(
    vsync: this,
    duration: const Duration(seconds: 5),
  );

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _sync();
  }

  @override
  void didUpdateWidget(TurtleProgress oldWidget) {
    super.didUpdateWidget(oldWidget);
    _sync();
  }

  void _sync() {
    final animate = widget.walking && !MediaQuery.disableAnimationsOf(context);
    if (animate && !_controller.isAnimating) {
      _controller.repeat();
    } else if (!animate) {
      _controller.stop();
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final value = widget.value;
    if (value == null) return _track(position: null);
    return TweenAnimationBuilder<double>(
      tween: Tween(end: value.clamp(0, 1).toDouble()),
      duration: const Duration(milliseconds: 400),
      builder: (context, position, _) => _track(position: position),
    );
  }

  int get _frame {
    if (!_controller.isAnimating) return 1;
    final frames = _TurtlePainter.legs.length;
    return (_controller.value * _stepsPerCrossing * frames).floor() % frames;
  }

  Widget _track({required double? position}) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        ExcludeSemantics(
          child: SizedBox(
            height: _TurtlePainter.size.height,
            child: LayoutBuilder(
              builder: (context, constraints) => AnimatedBuilder(
                animation: _controller,
                builder: (context, _) {
                  final travel =
                      constraints.maxWidth - _TurtlePainter.size.width;
                  final x = travel * (position ?? _controller.value);
                  return Stack(
                    children: [
                      Positioned(
                        // Kayarak değil, eski oyunlardaki gibi piksel piksel ilerler.
                        left:
                            (x / _TurtlePainter.pixel).floor() *
                            _TurtlePainter.pixel,
                        child: CustomPaint(
                          size: _TurtlePainter.size,
                          painter: _TurtlePainter(frame: _frame),
                        ),
                      ),
                    ],
                  );
                },
              ),
            ),
          ),
        ),
        LinearProgressIndicator(
          value: position,
          minHeight: 6,
          borderRadius: BorderRadius.zero,
        ),
      ],
    );
  }
}

/// Elle çizilmiş 17x9 piksellik, sağa bakan kaplumbağa. Her harf bir renktir.
class _TurtlePainter extends CustomPainter {
  const _TurtlePainter({required this.frame});

  final int frame;

  static const pixel = 2.0;
  static const size = Size(17 * pixel, 9 * pixel);

  static const _palette = {
    'o': Color(0xFF2F6B3A), // kabuk kenarı
    's': Color(0xFF4F9D4F), // kabuk
    'l': Color(0xFF8CCB6B), // kabuk deseni
    'g': Color(0xFFC9B870), // deri
    'd': Color(0xFF94834A), // arkadaki bacak
    'e': Color(0xFF26221A), // göz
  };

  static const _body = [
    '.....ooooo.......',
    '...oosslssoo.....',
    '..ossslslssso.ggg',
    '..osslssslsso.geg',
    '.osslssssslssoggg',
    '.ooooooooooooogg.',
    'ggggggggggggggg..',
  ];

  /// Yürüyüşün dört karesi; yalnızca bacaklar değişir.
  static const legs = [
    ['..gg.dd..dd.gg...', '.gg...dddd...gg..'],
    ['...ggd....ggd....', '...gg.....gg.....'],
    ['..dd.gg..gg.dd...', '.dd...gggg...dd..'],
    ['...dgg....dgg....', '....gg.....gg....'],
  ];

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()..isAntiAlias = false;
    final rows = [..._body, ...legs[frame]];
    for (var y = 0; y < rows.length; y++) {
      for (var x = 0; x < rows[y].length; x++) {
        final color = _palette[rows[y][x]];
        if (color == null) continue;
        canvas.drawRect(
          Rect.fromLTWH(x * pixel, y * pixel, pixel, pixel),
          paint..color = color,
        );
      }
    }
  }

  @override
  bool shouldRepaint(_TurtlePainter old) => old.frame != frame;
}
