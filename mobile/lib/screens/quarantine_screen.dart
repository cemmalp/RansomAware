import 'package:flutter/material.dart';

import '../format.dart';
import '../quarantine.dart';
import '../widgets/confirm_dialog.dart';
import '../widgets/layout.dart';
import '../widgets/risk_style.dart';

Future<void> openQuarantine(BuildContext context, QuarantineStore store) =>
    Navigator.push(
      context,
      MaterialPageRoute<void>(builder: (_) => QuarantineScreen(store: store)),
    );

/// Karantinadaki dosyalar; geri yüklenebilir veya kalıcı olarak silinebilir.
class QuarantineScreen extends StatefulWidget {
  const QuarantineScreen({super.key, required this.store});

  final QuarantineStore store;

  @override
  State<QuarantineScreen> createState() => _QuarantineScreenState();
}

class _QuarantineScreenState extends State<QuarantineScreen> {
  List<QuarantineItem>? _items;
  String? _loadError;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _reload();
  }

  Future<void> _reload() async {
    try {
      final items = await widget.store.list();
      if (mounted) setState(() => _items = items);
    } catch (_) {
      if (mounted) setState(() => _loadError = 'Karantina klasörü okunamadı.');
    }
  }

  Future<void> _restore(QuarantineItem item) async {
    final ok = await confirm(
      context,
      title: 'Dosya geri yüklensin mi?',
      body:
          '${item.fileName} "${item.level.label}" olarak değerlendirildi. Geri yüklenirse '
          'yeniden açılabilir hale gelir. Yalnızca güvenli olduğundan eminseniz devam edin.',
      action: 'Geri yükle',
    );
    if (ok) {
      await _act(
        () async => 'Geri yüklendi: ${await widget.store.restore(item)}',
      );
    }
  }

  Future<void> _delete(QuarantineItem item) async {
    final ok = await confirm(
      context,
      title: 'Kalıcı olarak silinsin mi?',
      body: '${item.fileName} karantinadan silinir. Bu işlem geri alınamaz.',
      action: 'Kalıcı sil',
    );
    if (ok) {
      await _act(() async {
        await widget.store.delete(item);
        return '${item.fileName} silindi.';
      });
    }
  }

  Future<void> _act(Future<String> Function() action) async {
    if (!mounted) return;
    setState(() => _busy = true);
    String message;
    try {
      message = await action();
    } on QuarantineException catch (e) {
      message = e.message;
    } catch (_) {
      message = 'İşlem tamamlanamadı.';
    }
    await _reload();
    if (!mounted) return;
    setState(() => _busy = false);
    ScaffoldMessenger.of(context)
        .showSnackBar(SnackBar(content: Text(message)));
  }

  @override
  Widget build(BuildContext context) {
    final items = _items;
    return Scaffold(
      appBar: AppBar(title: const Text('Karantina')),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            PageWidth(
              child: _loadError != null
                  ? ErrorNote(_loadError!)
                  : items == null
                  ? const LinearProgressIndicator(minHeight: 2)
                  : items.isEmpty
                  ? const Panel(
                      child: EmptyNote(
                        title: 'Karantinada dosya yok',
                        text:
                            'Karantinaya aldığınız riskli dosyalar burada açılamayacak '
                            'biçimde saklanır.',
                      ),
                    )
                  : PanelList(children: [for (final i in items) _tile(i)]),
            ),
          ],
        ),
      ),
    );
  }

  Widget _tile(QuarantineItem item) => ListTile(
    contentPadding: const EdgeInsets.only(left: 16, right: 4),
    title: Text(item.fileName, maxLines: 1, overflow: TextOverflow.ellipsis),
    subtitle: Text(
      '${formatSize(item.size)} · ${formatDateTime(item.quarantinedAt)}\n'
      '${item.originalPath}',
      maxLines: 3,
      overflow: TextOverflow.ellipsis,
    ),
    trailing: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Tag.risk(context, item.level),
        const SizedBox(width: 4),
        IconButton(
          tooltip: 'Geri yükle',
          icon: const Icon(Icons.restore),
          onPressed: _busy ? null : () => _restore(item),
        ),
        IconButton(
          tooltip: 'Kalıcı sil',
          icon: const Icon(Icons.delete_outline),
          onPressed: _busy ? null : () => _delete(item),
        ),
      ],
    ),
  );
}
