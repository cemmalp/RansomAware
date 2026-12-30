import 'package:flutter/foundation.dart';

import 'api/client.dart';
import 'api/models.dart';
import 'history.dart';
import 'pickers.dart';

/// Ana ekrandaki tek dosya taramasının durumu: seçilen dosya, mod, sonuç ve hata.
class FileScanController extends ChangeNotifier {
  FileScanController({
    required this.historyStore,
    required this.createApi,
    this.minBusy = const Duration(seconds: 2),
  });

  final HistoryStore historyStore;
  final RansomAwareApi Function() createApi;

  /// Hızlı mod çok kısa sürer; tarama ekranı görülebilsin diye sonuç en erken bu sürede gelir.
  final Duration minBusy;

  PickedFile? _file;
  AnalysisMode _mode = AnalysisMode.model;
  bool _busy = false;
  AnalysisResult? _result;
  String? _resultPath;
  String? _error;
  bool _disposed = false;

  PickedFile? get file => _file;
  AnalysisMode get mode => _mode;
  bool get busy => _busy;
  AnalysisResult? get result => _result;

  /// [result] hangi dosyaya aitse onun yolu; karantina için gerekir.
  String? get resultPath => _resultPath;
  String? get error => _error;

  /// Yeni dosya seçilince önceki sonuç ekrandan kalkar.
  void select(PickedFile file) => _update(() {
    _file = file;
    _result = null;
    _error = null;
  });

  /// Sonucu kapatır; ekran son taramalara döner.
  void clearResult() => _update(() => _result = null);

  /// Dosya karantinaya alındı; artık yerinde olmadığı için yeniden taranamaz.
  void fileMovedAway() => _update(() => _file = null);

  void setMode(AnalysisMode mode) => _update(() => _mode = mode);

  void showError(String? message) => _update(() => _error = message);

  Future<void> analyze() async {
    final file = _file;
    if (file == null) return;
    _update(() {
      _busy = true;
      _result = null;
      _error = null;
    });
    final api = createApi();
    final shown = Future<void>.delayed(minBusy);
    try {
      final result = await api.analyzeFile(
        file.path,
        fileName: file.name,
        mode: _mode,
      );
      await shown;
      _update(() {
        _result = result;
        _resultPath = file.path;
      });
      await _remember(result);
    } on ApiException catch (e) {
      showError(e.message);
    } catch (_) {
      showError('Beklenmeyen bir hata oluştu. Tekrar deneyin.');
    } finally {
      api.close();
      _update(() => _busy = false);
    }
  }

  /// Geçmişe yazılamaması, alınmış analiz sonucunu hataya çevirmez.
  Future<void> _remember(AnalysisResult result) async {
    try {
      await historyStore.add(result);
    } catch (e) {
      debugPrint('Geçmiş kaydedilemedi: $e');
    }
  }

  void _update(VoidCallback change) {
    change();
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
