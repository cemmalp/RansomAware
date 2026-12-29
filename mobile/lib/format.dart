/// Ekranlarda ortak kullanılan biçimlendirmeler.
library;

String formatSize(int bytes) {
  if (bytes < 1024) return '$bytes B';
  if (bytes < 1024 * 1024) return '${(bytes / 1024).toStringAsFixed(1)} KB';
  return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
}

/// Cihazın yerel saatiyle `21.12.2026 15:04`.
String formatDateTime(DateTime value) {
  final d = value.toLocal();
  String two(int n) => n.toString().padLeft(2, '0');
  return '${two(d.day)}.${two(d.month)}.${d.year} ${two(d.hour)}:${two(d.minute)}';
}

/// Kısa süre: "8 sn", "2 dk 5 sn".
String formatDuration(Duration d) {
  final seconds = d.inSeconds % 60;
  if (d.inMinutes == 0) return d.inSeconds == 0 ? '1 sn altı' : '$seconds sn';
  return '${d.inMinutes} dk $seconds sn';
}
