import 'package:flutter/material.dart';

import '../file_scan.dart';
import '../history.dart';
import '../pickers.dart';
import '../quarantine.dart';
import '../settings.dart';
import '../share.dart';
import '../widgets/file_scan_form.dart';
import '../widgets/quarantine_button.dart';
import '../widgets/result_view.dart';
import '../widgets/settings_dialog.dart';
import 'chat_screen.dart';
import 'folder_screen.dart';
import 'history_screen.dart';
import 'quarantine_screen.dart';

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
  late final Future<void> _settingsLoaded;
  late final ShareSource _share;
  late final _scan = FileScanController(
    historyStore: widget.historyStore,
    buildApi: widget.buildApi,
  );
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
    _scan.dispose();
    super.dispose();
  }

  // ---------------------------------------------------------------- dosya ve klasör

  /// "Paylaş → RansomAware" ile gelen dosya ana ekranda seçilen modla hemen taranır.
  Future<void> _onShared(SharedFileEvent event) async {
    await _settingsLoaded;
    if (!mounted) return;
    Navigator.of(context).popUntil((route) => route.isFirst);
    final path = event.path;
    if (event.error != null || path == null) {
      _scan.showError(event.error ?? 'Paylaşılan dosya okunamadı.');
      return;
    }
    if (_scan.busy) {
      _scan.showError('Önceki kontrol bitince dosyayı tekrar paylaşın.');
      return;
    }
    _scan.select(
      PickedFile(
        path: path,
        name: event.name ?? 'paylasilan-dosya',
        size: event.size,
      ),
    );
    await _analyze();
  }

  Future<void> _pick() async {
    final file = await widget.pickFile();
    if (file != null && mounted) _scan.select(file);
  }

  Future<void> _analyze() async {
    final settings = _settings;
    if (settings != null) await _scan.analyze(settings);
  }

  Future<void> _scanFolder() async {
    final settings = _settings;
    if (settings == null) return;
    if (settings.uri == null) {
      _scan.showError(FileScanController.invalidAddress);
      return;
    }
    _scan.showError(null);
    final String? path;
    try {
      path = await widget.pickFolder();
    } on UnsupportedError {
      if (mounted) {
        _scan.showError(
          'Klasör taraması bu cihazda desteklenmiyor. Dosyaları tek tek seçin.',
        );
      }
      return;
    }
    if (path == null || !mounted) return;
    final folder = path;
    _open(
      (_) => FolderScreen(
        path: folder,
        createApi: () => widget.buildApi(settings),
        historyStore: widget.historyStore,
        quarantineStore: _quarantine,
      ),
    );
  }

  // ---------------------------------------------------------------- diğer ekranlar

  void _open(WidgetBuilder builder) =>
      Navigator.push(context, MaterialPageRoute<void>(builder: builder));

  void _openChat() {
    final result = _scan.result;
    final settings = _settings;
    if (result == null || settings?.uri == null) return;
    _open(
      (_) => ChatScreen(
        result: result,
        createApi: () => widget.buildApi(settings!),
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

  Widget? _quarantineButton() {
    final store = _quarantine;
    final result = _scan.result;
    final path = _scan.resultPath;
    if (store == null || result == null || path == null) return null;
    if (!canQuarantine(result.riskLevel)) return null;
    return QuarantineButton(
      key: ObjectKey(result),
      store: store,
      path: path,
      result: result,
      onQuarantined: _scan.fileMovedAway,
    );
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: _scan,
    builder: (context, _) => Scaffold(
      appBar: _appBar(),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            FileScanForm(
              scan: _scan,
              ready: _settings != null,
              onPick: _pick,
              onScanFolder: _scanFolder,
              onAnalyze: _analyze,
            ),
            if (_scan.result != null) ...[
              const SizedBox(height: 16),
              ResultView(
                result: _scan.result!,
                onAsk: _openChat,
                quarantine: _quarantineButton(),
              ),
            ],
          ],
        ),
      ),
    ),
  );

  AppBar _appBar() => AppBar(
    title: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Image.asset('assets/logo.png', height: 32, excludeFromSemantics: true),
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
        onPressed: () =>
            _open((_) => HistoryScreen(store: widget.historyStore)),
      ),
      IconButton(
        tooltip: 'Sunucu ayarları',
        icon: const Icon(Icons.settings_outlined),
        onPressed: _settings == null || _scan.busy ? null : _openSettings,
      ),
    ],
  );
}
