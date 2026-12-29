import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

/// Uygulamanın tek görünüm kaynağı: renkler, yazı boyutları ve ortak bileşen biçimleri.
///
/// Renk yalnızca bilgi taşır: mavi eylemi, risk renkleri sonucu gösterir; kalan her şey
/// nötrdür.
ThemeData buildTheme(Brightness brightness) {
  final dark = brightness == Brightness.dark;
  final ground = dark ? const Color(0xFF101215) : const Color(0xFFF6F6F7);
  final panel = dark ? const Color(0xFF181B1F) : Colors.white;
  final raised = dark ? const Color(0xFF22262B) : const Color(0xFFEDEEF0);
  final line = dark ? const Color(0xFF2D3238) : const Color(0xFFDCDEE2);
  final control = dark ? const Color(0xFF4A515A) : const Color(0xFFB4B9C1);
  final ink = dark ? const Color(0xFFECEEF0) : const Color(0xFF16191D);
  final muted = dark ? const Color(0xFFA1A8B1) : const Color(0xFF5A626D);
  final accent = dark ? const Color(0xFF7BA7FF) : const Color(0xFF1F5FD6);
  final onAccent = dark ? const Color(0xFF0B1A36) : Colors.white;
  final error = dark ? const Color(0xFFFF8A80) : const Color(0xFFB3261E);

  final scheme = ColorScheme.fromSeed(seedColor: accent, brightness: brightness)
      .copyWith(
        primary: accent,
        onPrimary: onAccent,
        surface: ground,
        onSurface: ink,
        onSurfaceVariant: muted,
        surfaceContainerLowest: panel,
        surfaceContainerLow: panel,
        surfaceContainer: panel,
        surfaceContainerHigh: panel,
        surfaceContainerHighest: raised,
        outline: control,
        outlineVariant: line,
        error: error,
        surfaceTint: Colors.transparent,
      );

  // Sistemin kendi yazı tipi: Windows'ta Segoe UI, Android'de Roboto.
  final family = Typography.material2021(platform: defaultTargetPlatform)
      .black
      .bodyMedium
      ?.fontFamily;
  TextStyle text(double size, FontWeight weight, {Color? color}) => TextStyle(
    fontFamily: family,
    fontSize: size,
    fontWeight: weight,
    color: color ?? ink,
    height: 1.4,
    letterSpacing: 0,
  );
  final type = TextTheme(
    headlineSmall: text(24, FontWeight.w600),
    titleLarge: text(19, FontWeight.w600),
    titleMedium: text(15, FontWeight.w600),
    titleSmall: text(14, FontWeight.w600),
    bodyLarge: text(15, FontWeight.w400),
    bodyMedium: text(14, FontWeight.w400),
    bodySmall: text(13, FontWeight.w400, color: muted),
    labelLarge: text(14, FontWeight.w600),
    labelMedium: text(13, FontWeight.w500),
    labelSmall: text(12, FontWeight.w500),
  );

  final shape = RoundedRectangleBorder(borderRadius: BorderRadius.circular(6));
  const buttonPadding = EdgeInsets.symmetric(horizontal: 16);
  const buttonSize = Size(0, 40);
  OutlineInputBorder inputBorder(Color color, [double width = 1]) =>
      OutlineInputBorder(
        borderRadius: BorderRadius.circular(6),
        borderSide: BorderSide(color: color, width: width),
      );

  return ThemeData(
    useMaterial3: true,
    colorScheme: scheme,
    scaffoldBackgroundColor: ground,
    textTheme: type,
    hintColor: muted,
    splashFactory: NoSplash.splashFactory,
    appBarTheme: AppBarTheme(
      backgroundColor: panel,
      foregroundColor: ink,
      elevation: 0,
      scrolledUnderElevation: 0,
      centerTitle: false,
      titleTextStyle: type.titleMedium,
      iconTheme: IconThemeData(color: muted, size: 20),
      actionsIconTheme: IconThemeData(color: muted, size: 20),
      shape: Border(bottom: BorderSide(color: line)),
    ),
    dividerTheme: DividerThemeData(color: line, thickness: 1, space: 1),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        shape: shape,
        padding: buttonPadding,
        minimumSize: buttonSize,
        textStyle: type.labelLarge,
        disabledBackgroundColor: raised,
        disabledForegroundColor: muted,
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        shape: shape,
        padding: buttonPadding,
        minimumSize: buttonSize,
        foregroundColor: ink,
        iconColor: muted,
        iconSize: 18,
        side: BorderSide(color: control),
        textStyle: type.labelLarge,
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
        shape: shape,
        padding: const EdgeInsets.symmetric(horizontal: 12),
        minimumSize: const Size(0, 36),
        textStyle: type.labelLarge,
      ),
    ),
    iconButtonTheme: IconButtonThemeData(
      style: IconButton.styleFrom(shape: shape, iconSize: 20),
    ),
    inputDecorationTheme: InputDecorationTheme(
      isDense: true,
      filled: true,
      fillColor: panel,
      contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 13),
      hintStyle: type.bodyMedium?.copyWith(color: muted),
      enabledBorder: inputBorder(control),
      disabledBorder: inputBorder(line),
      focusedBorder: inputBorder(accent, 2),
      border: inputBorder(control),
    ),
    dialogTheme: DialogThemeData(
      backgroundColor: panel,
      elevation: 8,
      titleTextStyle: type.titleLarge,
      contentTextStyle: type.bodyMedium,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(8),
        side: BorderSide(color: line),
      ),
    ),
    popupMenuTheme: PopupMenuThemeData(
      color: panel,
      elevation: 4,
      textStyle: type.bodyMedium,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(6),
        side: BorderSide(color: line),
      ),
    ),
    snackBarTheme: SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      width: 420,
      shape: shape,
    ),
    listTileTheme: ListTileThemeData(
      titleTextStyle: type.bodyMedium?.copyWith(fontWeight: FontWeight.w500),
      subtitleTextStyle: type.bodySmall,
      iconColor: muted,
    ),
    progressIndicatorTheme: ProgressIndicatorThemeData(
      color: accent,
      linearTrackColor: raised,
    ),
  );
}
