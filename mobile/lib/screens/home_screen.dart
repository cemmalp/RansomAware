import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../api/client.dart';
import '../api/models.dart';
import '../format.dart';
import '../history.dart';
import '../quarantine.dart';
import '../settings.dart';
import '../share.dart';
import '../widgets/quarantine_button.dart';
import '../widgets/result_view.dart';
import '../widgets/settings_dialog.dart';
import '../widgets/turtle_progress.dart';
import 'chat_screen.dart';
import 'folder_screen.dart';
import 'history_screen.dart';
import 'quarantine_screen.dart';

/// Kullanıcının seçtiği dosya. Cihazda yalnızca yolu ve adı tutulur, içeriği açılmaz.
class PickedFile {
  const PickedFile({
    required this.path,
    required this.name,
    required this.size,
  });

  final String path;
  final String name;
  final int size;
}

typedef FilePickerFn = Future<PickedFile?> Function();
typedef FolderPickerFn = Future<String?> Function();

Future<PickedFile?> pickWithSystemPicker() async {
  final f = await FilePicker.pickFile();
  final path = f?.path;
  if (f == null || path == null) return null;
  return PickedFile(path: path, name: f.name, size: await f.length() ?? 0);
}

/// Android'de seçilen klasör `content://` adresidir ve dosya sistemi gibi listelenemez.
Future<String?> pickFolderWithSystemPicker() async {
  final uri = await FilePicker.pickDirectory();
  if (uri == null) return null;
  if (!uri.isScheme('file')) {
    throw UnsupportedError('Klasör listelenemiyor: ${uri.scheme}');
  }
  return uri.toFilePath();
}

class HomeScreen extends StatefulWidget {
  const HomeScreen({
    super.key,
    required this.settingsStore,
    this.historyStore = const HistoryStore(),
    this.pickFile = pickWithSystemPicker,
    this.pickFolder = pickFolderWithSystemPicker,
    this.buildApi = defaultApiBuilder,
    this.shareSource,
    this.quarantineStore,
  });

  final SettingsStore settingsStore;
  final HistoryStore historyStore;
  final FilePickerFn pickFile;
  final FolderPickerFn pickFolder;
  final ApiBuilder buildApi;

  /// Boşsa Android paylaş menüsü kullanılır.
  final ShareSource? shareSource;

  /// Boşsa cihazın karantina klasörü kullanılır (yalnızca Windows).
  final QuarantineStore? quarantineStore;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  ServerSettings? _settings;
  PickedFile? _file;
  AnalysisMode _mode = AnalysisMode.model;
  bool _busy = false;
  AnalysisResult? _result;

  /// [_result] hangi dosyaya aitse onun yolu; karantina için gerekir.
  String? _resultPath;
  String? _error;
  late final Future<void> _settingsLoaded;
  late final ShareSource _share;
  late final QuarantineStore? _quarantine =
      widget.quarantineStore ?? QuarantineStore.forDevice();

  @override
  void initState() {
    super.initState();
    _settingsLoaded = widget.settingsStore.load().then((s) {
      if (mounted) setState(() => _settings = s);
    });
    _share = widget.shareSource ?? AndroidShareSource();
    _share.listen(_onShared);
  }

  @override
  void dispose() {
    _share.dispose();
    super.dispose();
  }

  /// "Paylaş → RansomAware" ile gelen dosya ana ekranda seçilen modla hemen taranır.
  Future<void> _onShared(SharedFileEvent event) async {
    await _settingsLoaded;
    if (!mounted) return;
    Navigator.of(context).popUntil((route) => route.isFirst);
    final path = event.path;
    if (event.error != null || path == null) {
      setState(() => _error = event.error ?? 'Paylaşılan dosya okunamadı.');
      return;
    }
    if (_busy) {
      setState(
        () => _error = 'Önceki kontrol bitince dosyayı tekrar paylaşın.',
      );
      return;
    }
    setState(() {
      _file = PickedFile(
        path: path,
        name: event.name ?? 'paylasilan-dosya',
        size: event.size,
      );
      _result = null;
      _error = null;
    });
    await _analyze();
  }

  Future<void> _pick() async {
    final f = await widget.pickFile();
    if (f == null || !mounted) return;
    setState(() {
      _file = f;
      _result = null;
      _error = null;
    });
  }

  Future<void> _scanFolder() async {
    final settings = _settings;
    if (settings == null) return;
    if (settings.uri == null) {
      setState(() => _error = 'Sunucu adresi geçersiz. Ayarlardan düzeltin.');
      return;
    }
    setState(() => _error = null);
    final String? path;
    try {
      path = await widget.pickFolder();
    } on UnsupportedError {
      if (mounted) {
        setState(
          () => _error = 'Klasör taraması bu cihazda desteklenmiyor. Dosyaları tek tek seçin.',
        );
      }
      return;
    }
    if (path == null || !mounted) return;
    final folder = path;
    await Navigator.push(
      context,
      MaterialPageRoute<void>(
        builder: (_) => FolderScreen(
          path: folder,
          createApi: () => widget.buildApi(settings),
          historyStore: widget.historyStore,
          quarantineStore: _quarantine,
        ),
      ),
    );
  }

  Future<void> _analyze() async {
    final file = _file;
    final settings = _settings;
    if (file == null || settings == null) return;
    if (settings.uri == null) {
      setState(() => _error = 'Sunucu adresi geçersiz. Ayarlardan düzeltin.');
      return;
    }
    setState(() {
      _busy = true;
      _result = null;
      _error = null;
    });
    final api = widget.buildApi(settings);
    try {
      final r = await api.analyzeFile(
        file.path,
        fileName: file.name,
        mode: _mode,
      );
      if (mounted) {
        setState(() {
          _result = r;
          _resultPath = file.path;
        });
      }
      await _remember(r);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } catch (_) {
      if (mounted) {
        setState(() => _error = 'Beklenmeyen bir hata oluştu. Tekrar deneyin.');
      }
    } finally {
      api.close();
      if (mounted) setState(() => _busy = false);
    }
  }

  void _openChat() {
    final result = _result;
    final settings = _settings;
    if (result == null || settings == null || settings.uri == null) return;
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => ChatScreen(
          result: result,
          createApi: () => widget.buildApi(settings),
        ),
      ),
    );
  }

  Widget? _quarantineButton() {
    final store = _quarantine;
    final result = _result;
    final path = _resultPath;
    if (store == null || result == null || path == null) return null;
    if (!canQuarantine(result.riskLevel)) return null;
    return QuarantineButton(
      key: ObjectKey(result),
      store: store,
      path: path,
      result: result,
      // Dosya artık yerinde değil; yeniden taranamaz.
      onQuarantined: () => setState(() => _file = null),
    );
  }

  /// Geçmişe yazılamaması, alınmış analiz sonucunu hataya çevirmez.
  Future<void> _remember(AnalysisResult result) async {
    try {
      await widget.historyStore.add(result);
    } catch (e) {
      debugPrint('Geçmiş kaydedilemedi: $e');
    }
  }

  void _openHistory() {
    Navigator.push(
      context,
      MaterialPageRoute<void>(
        builder: (_) => HistoryScreen(store: widget.historyStore),
      ),
    );
  }

  Future<void> _openSettings() async {
    final current = _settings;
    if (current == null) return;
    final updated = await showDialog<ServerSettings>(
      context: context,
      builder: (_) =>
          SettingsDialog(initial: current, buildApi: widget.buildApi),
    );
    if (updated == null) return;
    await widget.settingsStore.save(updated);
    if (mounted) setState(() => _settings = updated);
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final file = _file;

    return Scaffold(
      appBar: AppBar(
        title: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Image.asset(
              'assets/logo.png',
              height: 32,
              excludeFromSemantics: true,
            ),
            const SizedBox(width: 10),
            const Text('RansomAware'),
          ],
        ),
        actions: [
          if (_quarantine != null)
            IconButton(
              tooltip: 'Karantina',
              icon: const Icon(Icons.inventory_2_outlined),
              onPressed: () => openQuarantine(context, _quarantine),
            ),
          IconButton(
            tooltip: 'Geçmiş',
            icon: const Icon(Icons.history),
            onPressed: _openHistory,
          ),
          IconButton(
            tooltip: 'Sunucu ayarları',
            icon: const Icon(Icons.settings_outlined),
            onPressed: _settings == null || _busy ? null : _openSettings,
          ),
        ],
      ),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Text(
              'Şüpheli dosyayı açmadan kontrol edin',
              style: theme.textTheme.titleLarge,
            ),
            const SizedBox(height: 4),
            Text(
              'Dosya cihazınızda açılmaz veya çalıştırılmaz; incelenmek üzere '
              'analiz sunucusuna gönderilir.',
              style: theme.textTheme.bodyMedium,
            ),
            const SizedBox(height: 16),
            Wrap(
              spacing: 12,
              runSpacing: 8,
              children: [
                OutlinedButton.icon(
                  onPressed: _busy ? null : _pick,
                  icon: const Icon(Icons.attach_file),
                  label: Text(file == null ? 'Dosya seç' : 'Başka dosya seç'),
                ),
                OutlinedButton.icon(
                  onPressed: _busy || _settings == null ? null : _scanFolder,
                  icon: const Icon(Icons.folder_open),
                  label: const Text('Klasör tara'),
                ),
              ],
            ),
            if (file != null)
              ListTile(
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.insert_drive_file_outlined),
                title: Text(file.name, overflow: TextOverflow.ellipsis),
                subtitle: Text(formatSize(file.size)),
              ),
            const SizedBox(height: 8),
            SegmentedButton<AnalysisMode>(
              segments: [
                for (final m in AnalysisMode.values)
                  ButtonSegment(value: m, label: Text(m.label)),
              ],
              selected: {_mode},
              onSelectionChanged: _busy
                  ? null
                  : (s) => setState(() => _mode = s.first),
            ),
            const SizedBox(height: 4),
            Text(_mode.description, style: theme.textTheme.bodySmall),
            const SizedBox(height: 16),
            FilledButton.icon(
              onPressed: file == null || _busy || _settings == null
                  ? null
                  : _analyze,
              icon: const Icon(Icons.shield_outlined),
              label: const Text('Kontrol et'),
            ),
            if (_busy) ...[
              const SizedBox(height: 16),
              Text(
                _mode == AnalysisMode.dual
                    ? 'Ayrıntılı inceleniyor… Yapay zekâ ajanları açıksa birkaç dakika sürebilir.'
                    : 'Analiz ediliyor…',
              ),
              const SizedBox(height: 8),
              const TurtleProgress(),
            ],
            if (_error != null) ...[
              const SizedBox(height: 16),
              Card(
                color: theme.colorScheme.errorContainer,
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Text(
                    _error!,
                    style: TextStyle(color: theme.colorScheme.onErrorContainer),
                  ),
                ),
              ),
            ],
            if (_result != null) ...[
              const SizedBox(height: 16),
              ResultView(
                result: _result!,
                onAsk: _openChat,
                quarantine: _quarantineButton(),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
