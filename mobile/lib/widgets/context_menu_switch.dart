import 'dart:io';

import 'package:flutter/material.dart';

import '../context_menu.dart';

/// Sağ tık menüsünü açıp kapatır; değişiklik hemen uygulanır.
class ContextMenuSwitch extends StatefulWidget {
  const ContextMenuSwitch({super.key, required this.menu});

  final ContextMenu menu;

  @override
  State<ContextMenuSwitch> createState() => _ContextMenuSwitchState();
}

class _ContextMenuSwitchState extends State<ContextMenuSwitch> {
  /// Boşsa durum henüz okunmadı veya değiştiriliyor.
  bool? _enabled;
  String? _error;

  @override
  void initState() {
    super.initState();
    _refresh();
  }

  Future<void> _change(bool value) async {
    setState(() {
      _enabled = null;
      _error = null;
    });
    try {
      await widget.menu.setEnabled(value);
    } on ContextMenuException catch (e) {
      _error = e.message;
    } on ProcessException {
      _error = 'Sağ tık menüsü değiştirilemedi.';
    }
    await _refresh();
  }

  Future<void> _refresh() async {
    var enabled = false;
    try {
      enabled = await widget.menu.isEnabled();
    } on ProcessException {
      _error = 'Sağ tık menüsünün durumu okunamadı.';
    }
    if (mounted) setState(() => _enabled = enabled);
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: const Text('Sağ tık menüsü'),
          subtitle: const Text(
            'Dosya ve klasörlere "${ContextMenu.label}" ekler. Windows 11\'de '
            '"Daha fazla seçenek göster" altındadır.',
          ),
          value: _enabled ?? false,
          onChanged: _enabled == null ? null : _change,
        ),
        if (_error != null)
          Text(_error!, style: TextStyle(color: theme.colorScheme.error)),
      ],
    );
  }
}
