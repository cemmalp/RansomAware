import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:flutter/material.dart';
import 'package:flutter/scheduler.dart';

/// Tarama sürerken dosyanın içinden okunan karakterlerin aktığı küçük siyah pencere.
///
/// Yalnızca görseldir: dosya metin olarak okunur, açılmaz veya çalıştırılmaz. [steps] sunucudaki
/// işlem sırasını anlatır; sunucu ilerleme bildirmediği için adımlar süreyle ilerler ve
/// sonuncusu tarama bitene kadar kalır.
class ScanTerminal extends StatefulWidget {
  const ScanTerminal({
    super.key,
    required this.steps,
    required this.path,
    required this.name,
  });

  final List<String> steps;

  /// İçeriği gösterilecek dosya; klasör taramasında sürekli değişir.
  final String? path;
  final String? name;

  static const stepTime = Duration(milliseconds: 600);

  @override
  State<ScanTerminal> createState() => _ScanTerminalState();
}

class _ScanTerminalState extends State<ScanTerminal>
    with SingleTickerProviderStateMixin {
  static const _rows = 9;
  static const _rowHeight = 15.0;
  static const _rowsPerSecond = 16;

  /// Klasörde dosyalar çok hızlı değişir; her dosya en az bu kadar ekranda kalır.
  static const _minPerFile = Duration(milliseconds: 500);

  static const _black = Color(0xFF070B08);
  static const _green = Color(0xFF3DDC5B);
  static const _mono = TextStyle(
    fontFamily: 'Consolas',
    fontFamilyFallback: ['monospace'],
    fontSize: 12,
    height: 1.25,
    letterSpacing: 0,
    color: _green,
  );

  late final Ticker _ticker = createTicker(_tick);

  /// Akışın satır cinsinden konumu; kesirli kısmı kaydırmayı verir.
  final _position = ValueNotifier<double>(0);

  /// Ekrandaki satırlar; en yenisi başta (üstte).
  final _shown = <String>[];
  List<String> _source = const [];
  int _next = 0;

  String? _path;
  String? _name;
  Duration _now = Duration.zero;
  Duration _switchedAt = Duration.zero;

  @override
  void initState() {
    super.initState();
    _load();
    // Alçak pencerede ekranın altında kalmasın.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      Scrollable.ensureVisible(
        context,
        alignmentPolicy: ScrollPositionAlignmentPolicy.keepVisibleAtEnd,
        duration: const Duration(milliseconds: 200),
      );
    });
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final animate = !MediaQuery.disableAnimationsOf(context);
    if (animate && !_ticker.isActive) {
      _ticker.start();
    } else if (!animate) {
      _ticker.stop();
    }
  }

  @override
  void dispose() {
    _ticker.dispose();
    _position.dispose();
    super.dispose();
  }

  void _tick(Duration now) {
    final step = _step;
    _now = now;
    if (widget.path != _path && now - _switchedAt >= _minPerFile) _load();
    final position = now.inMicroseconds / 1e6 * _rowsPerSecond;
    for (var i = _position.value.floor(); i < position.floor(); i++) {
      _pushRow();
    }
    _position.value = position;
    if (_step != step) setState(() {});
  }

  int get _step => min(
    _now.inMilliseconds ~/ ScanTerminal.stepTime.inMilliseconds,
    widget.steps.length - 1,
  );

  void _pushRow() {
    if (_source.isEmpty) return;
    _shown.insert(0, _source[_next]);
    _next = (_next + 1) % _source.length;
    // Fazladan bir satır, alttan çıkarken yarım görünür.
    if (_shown.length > _rows + 1) _shown.removeLast();
  }

  Future<void> _load() async {
    final path = _path = widget.path;
    final name = widget.name;
    _switchedAt = _now;
    if (path == null) return;
    final lines = await readForDisplay(path, name ?? path);
    if (!mounted || path != _path) return;
    setState(() {
      _name = name;
      _source = lines;
      _next = 0;
      // Animasyon kapalıysa akış yoktur; pencere boş kalmasın.
      if (!_ticker.isActive) {
        _shown
          ..clear()
          ..addAll(lines.take(_rows));
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final steps = widget.steps;
    final bold = _mono.copyWith(fontWeight: FontWeight.w700);
    return Container(
      padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
      decoration: BoxDecoration(
        color: _black,
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            steps.length == 1
                ? steps.single
                : '[${_step + 1}/${steps.length}] ${steps[_step]}',
            style: bold,
          ),
          Text(
            '> ${_name ?? '…'}',
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: _mono,
          ),
          const SizedBox(height: 6),
          ExcludeSemantics(
            child: ClipRect(
              child: SizedBox(
                height: _rows * _rowHeight,
                child: ValueListenableBuilder(
                  valueListenable: _position,
                  builder: (_, position, _) => Stack(
                    children: [
                      for (final (i, line) in _shown.indexed)
                        Positioned(
                          left: 0,
                          right: 0,
                          top: (i - 1 + position % 1) * _rowHeight,
                          height: _rowHeight,
                          child: Text(
                            line,
                            maxLines: 1,
                            softWrap: false,
                            overflow: TextOverflow.clip,
                            textScaler: TextScaler.noScaling,
                            style: _mono.copyWith(
                              // Aşağı indikçe söner.
                              color: _green.withValues(
                                alpha: 1 - 0.75 * i / _rows,
                              ),
                            ),
                          ),
                        ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

const _maxBytes = 32 * 1024;
const _lineLength = 160;

/// Parola ve anahtar tutan dosyalar ekrana (ör. sunumda projeksiyona) yansıtılmaz.
final _secret = RegExp(
  r'^\.env|^id_(rsa|dsa|ecdsa|ed25519)|\.(pem|key|pfx|p12|kdbx|jks|keystore)$',
  caseSensitive: false,
);
final _unprintable = RegExp(
  '[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff\ufffd]',
);

/// Dosyanın başını gösterilebilir satırlara çevirir; okunamayan karakterler nokta olur.
Future<List<String>> readForDisplay(String path, String name) async {
  if (_secret.hasMatch(name.split(RegExp(r'[/\\]')).last)) {
    return const ['Gizli bilgi içerebilir, içeriği gösterilmiyor.'];
  }
  final List<int> bytes;
  try {
    final file = await File(path).open();
    try {
      bytes = await file.read(_maxBytes);
    } finally {
      await file.close();
    }
  } on FileSystemException {
    return const []; // görsel öğe; okuma hatasını tarama kendisi bildirir
  }
  final lines = <String>[];
  for (final raw in _decode(bytes).split(RegExp(r'\r\n|\r|\n'))) {
    final line = raw.replaceAll('\t', '  ').replaceAll(_unprintable, '.');
    for (var i = 0; i < line.length; i += _lineLength) {
      final part = line.substring(i, min(i + _lineLength, line.length));
      if (part.contains(RegExp(r'[^.\s]'))) lines.add(part);
    }
  }
  return lines;
}

String _decode(List<int> bytes) {
  final text = utf8.decode(bytes, allowMalformed: true);
  final broken = '\ufffd'.allMatches(text).length;
  // Sondaki harf 32 KB sınırında bölünmüş olabilir; fazlası dosyanın metin olmadığını gösterir.
  return broken <= 3 ? text : latin1.decode(bytes);
}
