import 'dart:io';

import 'package:flutter/material.dart';

import '../api/client.dart';
import '../api/models.dart';
import '../file_scan.dart';
import '../history.dart';
import '../pickers.dart';
import '../quarantine.dart';
import '../share.dart';
import '../widgets/auto_watch_switch.dart';
import '../widgets/change_password_dialog.dart';
import '../widgets/file_scan_form.dart';
import '../widgets/layout.dart';
import '../widgets/quarantine_button.dart';
import '../widgets/recent_scans.dart';
import '../widgets/result_view.dart';
import 'chat_screen.dart';
import 'folder_screen.dart';
import 'history_screen.dart';
import 'link_screen.dart';
import 'quarantine_screen.dart';

/// Giriş yapmış kullanıcının ana ekranı. Oturum ve ayarları [AuthGate] yönetir.
class HomeScreen extends StatefulWidget {
  const HomeScreen({
    super.key,
    required this.username,
    required this.createApi,
    required this.onSettings,
    required this.onLogout,
    this.pickFile = pickWithSystemPicker,
    this.pickFolder = pickFolderWithSystemPicker,
    this.shareSource,
    this.quarantineStore,
    this.showAutoWatch,
  });

  final String username;

  /// Bu oturuma bağlı istemci; kayıtlar her zaman taramayı başlatan hesaba yazılır.
  final RansomAwareApi Function() createApi;
  final VoidCallback onSettings;
  final VoidCallback onLogout;
  final FilePickerFn pickFile;
  final FolderPickerFn pickFolder;

  /// Boşsa cihazınki kullanılır: Android'de paylaş, Windows'ta sağ tık menüsü.
  final ShareSource? shareSource;

  /// Boşsa cihazın karantina klasörü kullanılır (yalnızca Windows).
  final QuarantineStore? quarantineStore;

  /// Boşsa yalnızca Windows'ta gösterilir: izlenen klasör bu bilgisayarın klasörüdür.
  final bool? showAutoWatch;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  late final ShareSource _share;
  late final _history = HistoryStore(widget.createApi);
  late final _scan = FileScanController(
    historyStore: _history,
    createApi: widget.createApi,
  );
  int _recentVersion = 0;
  bool _folderOpen = false;
  late final QuarantineStore? _quarantine =
      widget.quarantineStore ?? QuarantineStore.forDevice();

  @override
  void initState() {
    super.initState();
    _share = widget.shareSource ?? ShareSource.forDevice();
    _share.listen(_onShared);
  }

  @override
  void dispose() {
    _share.dispose();
    _scan.dispose();
    super.dispose();
  }

  // ---------------------------------------------------------------- dosya ve klasör

  /// Paylaş veya sağ tık menüsünden gelen dosya, ana ekranda seçilen modla hemen taranır.
  Future<void> _onShared(SharedFileEvent event) async {
    if (!mounted) return;
    if (_folderOpen) {
      // Ekranı kapatmak, süren klasör taramasını yarıda keserdi.
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Yeni tarama için önce açık olan klasör taramasını kapatın.',
          ),
        ),
      );
      return;
    }
    Navigator.of(context).popUntil((route) => route.isFirst);
    final path = event.path;
    if (event.error != null || path == null) {
      _scan.showError(event.error ?? 'Paylaşılan dosya okunamadı.');
      return;
    }
    if (_scan.busy) {
      _scan.showError('Önceki kontrol bitince yeniden deneyin.');
      return;
    }
    if (event.isFolder) return _openFolder(path);
    _scan.select(
      PickedFile(
        path: path,
        name: event.name ?? 'paylasilan-dosya',
        size: event.size,
      ),
    );
    await _scan.analyze();
  }

  Future<void> _pick() async {
    final file = await widget.pickFile();
    if (file != null && mounted) _scan.select(file);
  }

  Future<void> _scanFolder() async {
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
    if (path != null && mounted) await _openFolder(path);
  }

  Future<void> _openFolder(String path) async {
    _folderOpen = true;
    await _open(
      (_) => FolderScreen(
        path: path,
        createApi: widget.createApi,
        historyStore: _history,
        quarantineStore: _quarantine,
        onAsk: _openChat,
      ),
    );
    _folderOpen = false;
  }

  // ---------------------------------------------------------------- diğer ekranlar

  /// Açılan ekranda geçmiş değişmiş olabilir; dönünce son taramalar yeniden okunur.
  Future<void> _open(WidgetBuilder builder) async {
    await Navigator.push(context, MaterialPageRoute<void>(builder: builder));
    if (mounted) setState(() => _recentVersion++);
  }

  void _openLinks() => _open(
    (_) => LinkScreen(
      username: widget.username,
      createApi: widget.createApi,
      historyStore: _history,
    ),
  );

  void _openHistory() =>
      _open((_) => HistoryScreen(store: _history, onAsk: _openChat));

  /// Yeni taranan, geçmişteki ve klasör içindeki dosyalar aynı sohbeti kullanır.
  void _openChat(AnalysisResult result) => _open(
    (_) => ChatScreen(
      result: result,
      username: widget.username,
      createApi: widget.createApi,
    ),
  );

  Widget? _quarantineButton() {
    final store = _quarantine;
    final result = _scan.result;
    final path = _scan.resultPath;
    if (store == null || result == null || path == null) return null;
    if (!result.riskLevel.risky) return null;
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
    builder: (context, _) {
      final form = FileScanForm(
        scan: _scan,
        onPick: _pick,
        onScanFolder: _scanFolder,
        onCheckLink: _openLinks,
        onAnalyze: _scan.analyze,
      );
      return Scaffold(
        appBar: _appBar(),
        body: SafeArea(
          child: isWide(context)
              ? Row(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    SizedBox(
                      width: 380,
                      child: SingleChildScrollView(
                        padding: const EdgeInsets.all(24),
                        child: form,
                      ),
                    ),
                    const VerticalDivider(width: 1),
                    Expanded(
                      child: SingleChildScrollView(
                        padding: const EdgeInsets.all(24),
                        child: PageWidth(child: _output()),
                      ),
                    ),
                  ],
                )
              : SingleChildScrollView(
                  padding: const EdgeInsets.all(16),
                  child: PageWidth(
                    maxWidth: 640,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [form, const SizedBox(height: 32), _output()],
                    ),
                  ),
                ),
        ),
      );
    },
  );

  /// Sonuç varsa sonuç, yoksa son taramalar.
  Widget _output() {
    final result = _scan.result;
    if (result == null) {
      return RecentScans(
        key: ValueKey(_recentVersion),
        store: _history,
        onShowAll: _openHistory,
        onAsk: _openChat,
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Expanded(
              child: Text(
                'Sonuç',
                style: Theme.of(context).textTheme.titleMedium,
              ),
            ),
            TextButton(
              onPressed: _scan.clearResult,
              child: const Text('Sonucu kapat'),
            ),
          ],
        ),
        const SizedBox(height: 8),
        ResultView(
          result: result,
          onAsk: () => _openChat(result),
          quarantine: _quarantineButton(),
        ),
      ],
    );
  }

  AppBar _appBar() {
    final wide = isWide(context);
    // Dar pencerede düğmelere yer kalsın diye yalnızca logo gösterilir.
    final named = MediaQuery.sizeOf(context).width >= 480;
    return AppBar(
      titleSpacing: wide ? 24 : 16,
      title: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Flexible(
            child: Image.asset(
              'assets/logo.png',
              height: 28,
              excludeFromSemantics: true,
            ),
          ),
          if (named) ...const [
            SizedBox(width: 10),
            Flexible(
              flex: 3,
              child: Text('RansomAware', overflow: TextOverflow.ellipsis),
            ),
          ],
        ],
      ),
      actions: [
        if (widget.showAutoWatch ?? Platform.isWindows) ...[
          AutoWatchSwitch(createApi: widget.createApi),
          const SizedBox(width: 4),
          _NavButton(
            label: 'İndirme geçmişi',
            icon: Icons.download_outlined,
            onPressed: () => _open(
              (_) => HistoryScreen.downloads(store: _history, onAsk: _openChat),
            ),
          ),
        ],
        _NavButton(
          label: 'Geçmiş',
          icon: Icons.history,
          onPressed: _openHistory,
        ),
        if (_quarantine != null)
          _NavButton(
            label: 'Karantina',
            icon: Icons.inventory_2_outlined,
            onPressed: () => openQuarantine(context, _quarantine),
          ),
        IconButton(
          tooltip: 'Ayarlar',
          icon: const Icon(Icons.settings_outlined),
          onPressed: _scan.busy ? null : widget.onSettings,
        ),
        PopupMenuButton<void>(
          tooltip: 'Hesap',
          icon: const Icon(Icons.account_circle_outlined),
          itemBuilder: (_) => [
            PopupMenuItem(enabled: false, child: Text(widget.username)),
            const PopupMenuDivider(),
            PopupMenuItem(
              onTap: () => changePassword(context, widget.createApi),
              child: const Text('Parolayı değiştir'),
            ),
            PopupMenuItem(
              onTap: widget.onLogout,
              child: const Text('Çıkış yap'),
            ),
          ],
        ),
        SizedBox(width: wide ? 12 : 0),
      ],
    );
  }
}

/// Geniş pencerede yazılı, dar pencerede simgeli üst düğme.
class _NavButton extends StatelessWidget {
  const _NavButton({
    required this.label,
    required this.icon,
    required this.onPressed,
  });

  final String label;
  final IconData icon;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) => isWide(context)
      ? TextButton(
          onPressed: onPressed,
          style: TextButton.styleFrom(
            foregroundColor: Theme.of(context).colorScheme.onSurface,
          ),
          child: Text(label),
        )
      : IconButton(tooltip: label, icon: Icon(icon), onPressed: onPressed);
}
