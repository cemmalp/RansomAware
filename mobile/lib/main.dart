import 'package:flutter/material.dart';

import 'screens/home_screen.dart';
import 'settings.dart';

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
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFF1E3A5F)),
        useMaterial3: true,
      ),
      darkTheme: ThemeData(
        colorScheme: ColorScheme.fromSeed(
          seedColor: const Color(0xFF1E3A5F),
          brightness: Brightness.dark,
        ),
        useMaterial3: true,
      ),
      home: home ?? HomeScreen(settingsStore: settingsStore),
    );
  }
}
