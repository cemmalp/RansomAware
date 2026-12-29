import 'dart:io';

typedef ProcessRunner = Future<ProcessResult> Function(
  String executable,
  List<String> arguments,
);

/// Windows'ta dosya ve klasörlerin sağ tık menüsündeki "RansomAware ile tara" satırı.
///
/// Yalnızca giriş yapmış Windows kullanıcısının kayıtlarına (HKCU) yazılır; yönetici izni
/// gerekmez ve kapatılınca eklenen anahtarların tamamı silinir.
class ContextMenu {
  ContextMenu({required this.executable, this.run = Process.run});

  /// Windows dışında `null`.
  static ContextMenu? forDevice() => Platform.isWindows
      ? ContextMenu(executable: Platform.resolvedExecutable)
      : null;

  static const label = 'RansomAware ile tara';
  static const keys = [
    r'HKCU\Software\Classes\*\shell\RansomAware',
    r'HKCU\Software\Classes\Directory\shell\RansomAware',
  ];

  final String executable;
  final ProcessRunner run;

  /// Adıyla çağrılırsa Windows, bulunulan klasördeki sahte bir `reg.exe`yi açabilir.
  static final _reg =
      '${Platform.environment['SystemRoot'] ?? r'C:\Windows'}\\System32\\reg.exe';

  String get command => '"$executable" --scan "%1"';

  /// Menü açık ve bu uygulamayı gösteriyor mu? Uygulama taşınmışsa kapalı sayılır.
  Future<bool> isEnabled() async {
    for (final key in keys) {
      final result = await run(_reg, ['query', '$key\\command', '/ve']);
      if (result.exitCode != 0) return false;
      final output = '${result.stdout}'.toLowerCase();
      if (!output.contains(command.toLowerCase())) return false;
    }
    return true;
  }

  Future<void> setEnabled(bool enabled) => enabled ? _add() : _remove();

  Future<void> _add() async {
    for (final key in keys) {
      await _write([key, '/ve', '/d', label]);
      await _write([key, '/v', 'Icon', '/d', '"$executable"']);
      // Her dosya için ayrı istek gitmesin: tek öğe seçiliyken görünür.
      await _write([key, '/v', 'MultiSelectModel', '/d', 'Single']);
      await _write(['$key\\command', '/ve', '/d', command]);
    }
  }

  Future<void> _write(List<String> arguments) async {
    final result = await run(_reg, ['add', ...arguments, '/f']);
    if (result.exitCode != 0) {
      throw const ContextMenuException('Sağ tık menüsü eklenemedi.');
    }
  }

  Future<void> _remove() async {
    for (final key in keys) {
      if ((await run(_reg, ['query', key])).exitCode != 0) continue;
      final result = await run(_reg, ['delete', key, '/f']);
      if (result.exitCode != 0) {
        throw const ContextMenuException('Sağ tık menüsü kaldırılamadı.');
      }
    }
  }
}

class ContextMenuException implements Exception {
  const ContextMenuException(this.message);

  final String message;
}
