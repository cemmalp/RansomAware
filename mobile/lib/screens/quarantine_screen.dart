import 'package:flutter/material.dart';

import '../format.dart';
import '../quarantine.dart';
import '../widgets/confirm_dialog.dart';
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
        child: _loadError != null
            ? Center(child: Text(_loadError!))
            : items == null
            ? const Center(child: CircularProgressIndicator())
            : items.isEmpty
            ? const Center(child: Text('Karantinada dosya yok'))
            : ListView.separated(
                padding: const EdgeInsets.symmetric(vertical: 8),
                itemCount: items.length,
                separatorBuilder: (_, _) => const Divider(height: 1),
                itemBuilder: (context, i) => _tile(items[i]),
              ),
      ),
    );
  }

  Widget _tile(QuarantineItem item) {
    final style = RiskStyle.of(item.level);
    return ListTile(
      leading: CircleAvatar(
        backgroundColor: style.color,
        child: Icon(style.icon, color: Colors.white),
      ),
      title: Text(item.fileName, maxLines: 1, overflow: TextOverflow.ellipsis),
      subtitle: Text(
        '${item.level.label} · ${formatSize(item.size)} · '
        '${formatDateTime(item.quarantinedAt)}\n${item.originalPath}',
        maxLines: 3,
        overflow: TextOverflow.ellipsis,
      ),
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          IconButton(
            tooltip: 'Geri yükle',
            icon: const Icon(Icons.restore),
            onPressed: _busy ? null : () => _restore(item),
          ),
          IconButton(
            tooltip: 'Kalıcı sil',
            icon: const Icon(Icons.delete_forever_outlined),
            onPressed: _busy ? null : () => _delete(item),
          ),
        ],
      ),
    );
  }
}
