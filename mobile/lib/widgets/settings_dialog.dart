import 'package:flutter/material.dart';

import '../api/client.dart';
import '../context_menu.dart';
import '../settings.dart';
import 'context_menu_switch.dart';

/// Sunucu adresi, API anahtarı ve (Windows'ta) sağ tık menüsü penceresi. Kaydedilirse yeni ayarları döndürür.
class SettingsDialog extends StatefulWidget {
  const SettingsDialog({
    super.key,
    required this.initial,
    required this.buildApi,
  });

  final ServerSettings initial;
  final ApiBuilder buildApi;

  @override
  State<SettingsDialog> createState() => _SettingsDialogState();
}

class _SettingsDialogState extends State<SettingsDialog> {
  late final _url = TextEditingController(text: widget.initial.baseUrl);
  late final _key = TextEditingController(text: widget.initial.apiKey);
  String? _status;
  bool _testing = false;
  final _contextMenu = ContextMenu.forDevice();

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
      title: const Text('Ayarlar'),
      content: SizedBox(
        width: 400,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            TextField(
              controller: _url,
              keyboardType: TextInputType.url,
              decoration: const InputDecoration(
                labelText: 'Sunucu adresi',
                hintText: 'http://192.168.1.10:8000',
              ),
            ),
            const SizedBox(height: 12),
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
            if (_contextMenu case final menu?) ...[
              const Divider(height: 24),
              ContextMenuSwitch(menu: menu),
            ],
          ],
        ),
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
