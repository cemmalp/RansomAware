import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../api/client.dart';
import '../api/models.dart';
import '../settings.dart';
import '../widgets/result_view.dart';

/// Kullanıcının seçtiği dosya. Telefonda yalnızca yolu ve adı tutulur, içeriği açılmaz.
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
typedef ApiBuilder = RansomAwareApi Function(ServerSettings settings);

Future<PickedFile?> pickWithSystemPicker() async {
  final f = await FilePicker.pickFile();
  final path = f?.path;
  if (f == null || path == null) return null;
  return PickedFile(path: path, name: f.name, size: await f.length() ?? 0);
}

RansomAwareApi defaultApiBuilder(ServerSettings s) =>
    RansomAwareApi(baseUrl: s.uri!, apiKey: s.apiKey);

class HomeScreen extends StatefulWidget {
  const HomeScreen({
    super.key,
    required this.settingsStore,
    this.pickFile = pickWithSystemPicker,
    this.buildApi = defaultApiBuilder,
  });

  final SettingsStore settingsStore;
  final FilePickerFn pickFile;
  final ApiBuilder buildApi;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  ServerSettings? _settings;
  PickedFile? _file;
  AnalysisMode _mode = AnalysisMode.dual;
  bool _busy = false;
  AnalysisResult? _result;
  String? _error;

  @override
  void initState() {
    super.initState();
    widget.settingsStore.load().then((s) {
      if (mounted) setState(() => _settings = s);
    });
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
      if (mounted) setState(() => _result = r);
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

  Future<void> _openSettings() async {
    final current = _settings;
    if (current == null) return;
    final updated = await showDialog<ServerSettings>(
      context: context,
      builder: (_) =>
          _SettingsDialog(initial: current, buildApi: widget.buildApi),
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
        title: const Text('RansomAware'),
        actions: [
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
              'Dosya telefonunuzda açılmaz veya çalıştırılmaz; incelenmek üzere '
              'analiz sunucusuna gönderilir.',
              style: theme.textTheme.bodyMedium,
            ),
            const SizedBox(height: 16),
            OutlinedButton.icon(
              onPressed: _busy ? null : _pick,
              icon: const Icon(Icons.attach_file),
              label: Text(file == null ? 'Dosya seç' : 'Başka dosya seç'),
            ),
            if (file != null)
              ListTile(
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.insert_drive_file_outlined),
                title: Text(file.name, overflow: TextOverflow.ellipsis),
                subtitle: Text(_formatSize(file.size)),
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
              const LinearProgressIndicator(),
              const SizedBox(height: 8),
              Text(
                _mode == AnalysisMode.dual
                    ? 'Analiz ediliyor… Ayrıntılı modda birkaç dakika sürebilir.'
                    : 'Analiz ediliyor…',
              ),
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
              ResultView(result: _result!),
            ],
          ],
        ),
      ),
    );
  }
}

String _formatSize(int bytes) {
  if (bytes < 1024) return '$bytes B';
  if (bytes < 1024 * 1024) return '${(bytes / 1024).toStringAsFixed(1)} KB';
  return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
}

class _SettingsDialog extends StatefulWidget {
  const _SettingsDialog({required this.initial, required this.buildApi});

  final ServerSettings initial;
  final ApiBuilder buildApi;

  @override
  State<_SettingsDialog> createState() => _SettingsDialogState();
}

class _SettingsDialogState extends State<_SettingsDialog> {
  late final _url = TextEditingController(text: widget.initial.baseUrl);
  late final _key = TextEditingController(text: widget.initial.apiKey);
  String? _status;
  bool _testing = false;

  ServerSettings get _current =>
      ServerSettings(baseUrl: _url.text.trim(), apiKey: _key.text);

  Future<void> _test() async {
    if (_current.uri == null) {
      setState(() => _status = 'Adres http:// veya https:// ile başlamalı.');
      return;
    }
    setState(() {
      _testing = true;
      _status = null;
    });
    final api = widget.buildApi(_current);
    try {
      await api.health();
      _status = 'Bağlantı başarılı.';
    } on ApiException catch (e) {
      _status = e.message;
    } catch (_) {
      _status = 'Sunucu beklenmeyen bir yanıt verdi.';
    } finally {
      api.close();
      if (mounted) setState(() => _testing = false);
    }
  }

  @override
  void dispose() {
    _url.dispose();
    _key.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Sunucu ayarları'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          TextField(
            controller: _url,
            keyboardType: TextInputType.url,
            decoration: const InputDecoration(
              labelText: 'Sunucu adresi',
              hintText: 'http://192.168.1.10:8000',
            ),
          ),
          TextField(
            controller: _key,
            obscureText: true,
            decoration: const InputDecoration(
              labelText: 'API anahtarı (varsa)',
            ),
          ),
          const SizedBox(height: 12),
          if (_testing) const LinearProgressIndicator(),
          if (_status != null) Text(_status!),
        ],
      ),
      actions: [
        TextButton(
          onPressed: _testing ? null : _test,
          child: const Text('Bağlantıyı test et'),
        ),
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Vazgeç'),
        ),
        FilledButton(
          onPressed: () {
            if (_current.uri == null) {
              setState(
                () => _status = 'Adres http:// veya https:// ile başlamalı.',
              );
              return;
            }
            Navigator.pop(context, _current);
          },
          child: const Text('Kaydet'),
        ),
      ],
    );
  }
}
