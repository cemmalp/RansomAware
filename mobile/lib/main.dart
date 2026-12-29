import 'package:flutter/material.dart';

import 'screens/auth_gate.dart';
import 'settings.dart';
import 'theme.dart';

void main() {
  runApp(RansomAwareApp(settingsStore: SettingsStore()));
}

class RansomAwareApp extends StatelessWidget {
  const RansomAwareApp({super.key, required this.settingsStore, this.home});

  final SettingsStore settingsStore;

  /// Testlerde ana ekranı değiştirmek için.
  final Widget? home;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'RansomAware',
      debugShowCheckedModeBanner: false,
      theme: buildTheme(Brightness.light),
      darkTheme: buildTheme(Brightness.dark),
      home: home ?? AuthGate(settingsStore: settingsStore),
    );
  }
}
