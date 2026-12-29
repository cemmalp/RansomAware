import 'dart:async';

import 'package:flutter/material.dart';

import '../api/client.dart';
import '../api/models.dart';

/// Sağ üstteki "Auto Watch" anahtarı: İndirilenler klasörünün izlenmesini açar, kapatır.
///
/// İzlemeyi sunucu yapar. Durum düzenli sorulur, böylece sunucu kapanınca anahtar yeşil
/// kalmaz.
class AutoWatchSwitch extends StatefulWidget {
  const AutoWatchSwitch({super.key, required this.createApi});

  final RansomAwareApi Function() createApi;

  static const refreshInterval = Duration(seconds: 4);
  static const onColor = Color(0xFF1E8E4E);
  static const offColor = Color(0xFF7B828B);

  @override
  State<AutoWatchSwitch> createState() => _AutoWatchSwitchState();
}

class _AutoWatchSwitchState extends State<AutoWatchSwitch> {
  late final RansomAwareApi _api = widget.createApi();
  late final Timer _timer;
  AutoWatchStatus? _status;
  String? _error;
  bool _refreshing = false;
  bool _switching = false;

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(AutoWatchSwitch.refreshInterval, (_) => _refresh());
    _refresh();
  }

  @override
  void dispose() {
    _timer.cancel();
    _api.close();
    super.dispose();
  }

  Future<void> _refresh() async {
    if (_refreshing || _switching) return;
    _refreshing = true;
    // Anahtara basılmadan önce sorulmuş eski durum yenisinin üstüne yazılmaz.
    await _update(_api.autoWatch, stillWanted: () => !_switching);
    _refreshing = false;
  }

  Future<void> _switch(bool enabled) async {
    setState(() => _switching = true);
    await _update(() => _api.setAutoWatch(enabled));
    if (!mounted) return;
    setState(() => _switching = false);
    if (_error case final error?) {
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text('Auto Watch: $error')));
    }
  }

  Future<void> _update(
    Future<AutoWatchStatus> Function() call, {
    bool Function()? stillWanted,
  }) async {
    AutoWatchStatus? status;
    String? error;
    try {
      status = await call();
    } on ApiException catch (e) {
      error = e.message;
    } catch (_) {
      error = 'Sunucudan beklenmeyen yanıt geldi.';
    }
    if (!mounted || !(stillWanted?.call() ?? true)) return;
    setState(() {
      _status = status;
      _error = error;
    });
  }

  String get _tooltip {
    final s = _status;
    if (_error != null) return _error!;
    if (s == null) return 'Durum soruluyor…';
    if (!s.available) return 'Bu sunucuda kullanılamıyor';
    return s.enabled
        ? 'Açık: yeni inen dosyalar inceleniyor'
        : 'Kapalı: yeni inen dosyalar incelenmiyor';
  }

  @override
  Widget build(BuildContext context) {
    final s = _status;
    final ready = s != null && s.available && !_switching;
    return Tooltip(
      message: _tooltip,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (MediaQuery.sizeOf(context).width >= 600) ...[
            Text('Auto Watch', style: Theme.of(context).textTheme.labelLarge),
            const SizedBox(width: 8),
          ],
          Semantics(
            label: 'Auto Watch',
            child: SizedBox(
              height: 26,
              child: FittedBox(
                child: Switch(
                  value: s?.enabled ?? false,
                  onChanged: ready ? _switch : null,
                  activeThumbColor: Colors.white,
                  activeTrackColor: AutoWatchSwitch.onColor,
                  inactiveThumbColor: Colors.white,
                  inactiveTrackColor: AutoWatchSwitch.offColor,
                  trackOutlineColor: const WidgetStatePropertyAll(
                    Colors.transparent,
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
