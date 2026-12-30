import 'package:flutter/material.dart';

import '../api/client.dart';
import '../api/models.dart';
import '../history.dart';
import '../link_check.dart';
import '../widgets/layout.dart';
import '../widgets/mode_picker.dart';
import '../widgets/result_view.dart';
import '../widgets/risk_style.dart';
import '../widgets/turtle_progress.dart';
import 'chat_screen.dart';

/// Bağlantıyı, dosya bu cihaza inmeden sanal makinede kontrol eder.
class LinkScreen extends StatefulWidget {
  const LinkScreen({
    super.key,
    required this.username,
    required this.createApi,
    required this.historyStore,
  });

  final String username;
  final RansomAwareApi Function() createApi;
  final HistoryStore historyStore;

  @override
  State<LinkScreen> createState() => _LinkScreenState();
}

class _LinkScreenState extends State<LinkScreen> {
  late final _check = LinkCheckController(
    historyStore: widget.historyStore,
    createApi: widget.createApi,
  );
  final _url = TextEditingController();

  @override
  void dispose() {
    _check.dispose();
    _url.dispose();
    super.dispose();
  }

  void _submit() {
    final url = _url.text.trim();
    if (url.isNotEmpty && _check.machine != LinkMachine.missing) {
      _check.check(url);
    }
  }

  void _openChat(AnalysisResult result) => Navigator.push(
    context,
    MaterialPageRoute<void>(
      builder: (_) => ChatScreen(
        result: result,
        username: widget.username,
        createApi: widget.createApi,
      ),
    ),
  );

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Link kontrolü')),
    body: SafeArea(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: PageWidth(
          maxWidth: 720,
          child: ListenableBuilder(
            listenable: Listenable.merge([_check, _url]),
            builder: (context, _) => _content(context),
          ),
        ),
      ),
    ),
  );

  Widget _content(BuildContext context) {
    final type = Theme.of(context).textTheme;
    final missing = _check.machine == LinkMachine.missing;
    final result = _check.result;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text('Dosyayı indirmeden önce kontrol edin', style: type.titleLarge),
        const SizedBox(height: 6),
        Text(
          'Bağlantı ayrı bir sanal makinede açılır. Dosya orada, çalıştırılmadan '
          'incelenir; bu cihaza inmez.',
          style: type.bodySmall,
        ),
        const SizedBox(height: 24),
        Text('Bağlantı', style: type.titleSmall),
        const SizedBox(height: 8),
        TextField(
          controller: _url,
          enabled: !_check.busy && !missing,
          autocorrect: false,
          enableSuggestions: false,
          keyboardType: TextInputType.url,
          decoration: const InputDecoration(
            hintText: 'https://ornek.com/dosya.exe',
          ),
          onSubmitted: (_) => _submit(),
        ),
        const SizedBox(height: 24),
        ModePicker(
          mode: _check.mode,
          enabled: !_check.busy && !missing,
          onChanged: _check.setMode,
        ),
        const SizedBox(height: 16),
        FilledButton(
          onPressed: _check.busy || missing || _url.text.trim().isEmpty
              ? null
              : _submit,
          child: const Text('Kontrol et'),
        ),
        const SizedBox(height: 12),
        if (missing)
          const ErrorNote('Bu sunucuda link kontrolü için sanal makine yok.')
        else
          Text(_status, style: type.bodySmall),
        if (_check.busy) ...[const SizedBox(height: 8), const TurtleProgress()],
        if (_check.error case final error?) ...[
          const SizedBox(height: 16),
          ErrorNote(error),
        ],
        if (result != null) ...[
          const SizedBox(height: 32),
          _LinkResultView(result: result, onAsk: _openChat),
        ],
      ],
    );
  }

  String get _status => switch (_check.machine) {
    null => 'Sanal makine soruluyor…',
    LinkMachine.ready => 'Sanal makine hazır.',
    LinkMachine.busy => 'Dosya sanal makinede indiriliyor ve inceleniyor…',
    _ when _check.busy => 'Sanal makine temiz haliyle açılıyor, ardından bağlantı kontrol edilecek…',
    LinkMachine.starting => 'Sanal makine temiz haliyle açılıyor…',
    _ => 'Sanal makine kapalı; kontrol başlayınca açılır.',
  };
}

/// İndirme olmadığı için fidye yazılımı riski de yoktur; ancak sayfanın kendisi incelenmediğinden
/// "Güvenli" kararı verilmez, sahte bir giriş ekranı da bu sonucu alır.
class _NoDownload extends StatelessWidget {
  @override
  Widget build(BuildContext context) {
    final type = Theme.of(context).textTheme;
    final style = RiskStyle.of(RiskLevel.safe);
    final color = style.color(context);
    return Panel(
      padding: const EdgeInsets.all(20),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(style.icon, size: 28, color: color),
          const SizedBox(width: 16),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Dosya indirmiyor',
                  style: type.titleLarge?.copyWith(color: color),
                ),
                const SizedBox(height: 6),
                const Text(
                  'Bu bir indirme linki değil, web sayfası açıyor. Dosya '
                  'inmediği için fidye yazılımı riski görünmüyor.',
                ),
                const SizedBox(height: 6),
                Text(
                  'Sayfanın sahte olup olmadığı kontrol edilmedi. Parola veya '
                  'kart bilgisi girmeden önce site adına bakın. Sayfadaki '
                  'indirme düğmesinin linkini ayrıca kontrol edebilirsiniz.',
                  style: type.bodySmall,
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _LinkResultView extends StatelessWidget {
  const _LinkResultView({required this.result, required this.onAsk});

  final LinkResult result;
  final void Function(AnalysisResult) onAsk;

  @override
  Widget build(BuildContext context) {
    final type = Theme.of(context).textTheme;
    final analysis = result.analysis;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text('Bağlantı', style: type.titleMedium),
        const SizedBox(height: 8),
        PanelList(
          children: [
            _row(context, Icons.public, 'Site: ${result.finalHost}'),
            for (final warning in result.warnings)
              _row(context, Icons.warning_amber_rounded, warning),
          ],
        ),
        const SizedBox(height: 24),
        if (analysis != null)
          ResultView(result: analysis, onAsk: () => onAsk(analysis))
        else
          _NoDownload(),
      ],
    );
  }

  Widget _row(BuildContext context, IconData icon, String text) => Padding(
    padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
    child: Row(
      children: [
        Icon(icon, size: 18, color: Theme.of(context).hintColor),
        const SizedBox(width: 12),
        Expanded(child: Text(text)),
      ],
    ),
  );
}
