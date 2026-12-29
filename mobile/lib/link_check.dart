import 'dart:async';

import 'package:flutter/foundation.dart';

import 'api/client.dart';
import 'api/models.dart';
import 'history.dart';

/// Link kontrolü ekranının durumu: sanal makine, süren kontrol, sonuç ve hata.
class LinkCheckController extends ChangeNotifier {
  LinkCheckController({required this.historyStore, required this.createApi})
    : _api = createApi() {
    _timer = Timer.periodic(refreshInterval, (_) => _refresh());
    _load(_api.prepareLinks);
  }

  static const refreshInterval = Duration(seconds: 3);

  final HistoryStore historyStore;
  final RansomAwareApi Function() createApi;
  final RansomAwareApi _api;
  late final Timer _timer;

  LinkMachine? _machine;
  AnalysisMode _mode = AnalysisMode.model;
  bool _asking = false;
  bool _busy = false;
  LinkResult? _result;
  String? _error;
  bool _disposed = false;

  /// Sunucudan ilk yanıt gelene kadar boştur.
  LinkMachine? get machine => _machine;
  AnalysisMode get mode => _mode;
  bool get busy => _busy;
  LinkResult? get result => _result;
  String? get error => _error;

  void setMode(AnalysisMode mode) => _update(() => _mode = mode);

  Future<void> check(String url) async {
    if (_busy) return;
    _update(() {
      _busy = true;
      _result = null;
      _error = null;
    });
    try {
      final result = await _api.checkLink(url, mode: _mode);
      _update(() => _result = result);
      if (result.analysis case final analysis?) await _remember(analysis);
    } on ApiException catch (e) {
      _update(() => _error = e.message);
    } catch (_) {
      _update(() => _error = 'Beklenmeyen bir hata oluştu. Tekrar deneyin.');
    } finally {
      _update(() => _busy = false);
    }
  }

  Future<void> _refresh() => _load(_api.linkMachine);

  Future<void> _load(Future<LinkMachine> Function() call) async {
    if (_asking) return;
    _asking = true;
    try {
      final machine = await call();
      _update(() => _machine = machine);
    } on ApiException catch (e) {
      // 409: sunucuda sanal makine kurulu değil.
      if (e.statusCode == 409) _update(() => _machine = LinkMachine.missing);
    } catch (_) {
      // Durum bir sonraki sorguda yeniden alınır; kontrolün kendi hatası ayrıca gösterilir.
    } finally {
      _asking = false;
    }
  }

  /// Geçmişe yazılamaması, alınmış sonucu hataya çevirmez.
  Future<void> _remember(AnalysisResult result) async {
    try {
      await historyStore.add(result);
    } catch (e) {
      debugPrint('Geçmiş kaydedilemedi: $e');
    }
  }

  void _update(VoidCallback change) {
    if (_disposed) return;
    change();
    notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _timer.cancel();
    _api.close();
    super.dispose();
  }
}
