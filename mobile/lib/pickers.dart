import 'package:file_picker/file_picker.dart';

/// Kullanıcının seçtiği dosya. Cihazda yalnızca yolu ve adı tutulur, içeriği açılmaz.
class PickedFile {
  const PickedFile({
    required this.path,
    required this.name,
    required this.size,
  });

  final String path;
  final String name;
  final int size;
}

typedef FilePickerFn = Future<PickedFile?> Function();
typedef FolderPickerFn = Future<String?> Function();

Future<PickedFile?> pickWithSystemPicker() async {
  final f = await FilePicker.pickFile();
  final path = f?.path;
  if (f == null || path == null) return null;
  return PickedFile(path: path, name: f.name, size: await f.length() ?? 0);
}

/// Klasör yolu; Android'de `content://` adresi (bkz. `FolderSource`).
Future<String?> pickFolderWithSystemPicker() async {
  final uri = await FilePicker.pickDirectory();
  if (uri == null) return null;
  if (uri.isScheme('file')) return uri.toFilePath();
  if (uri.isScheme('content')) return uri.toString();
  throw UnsupportedError('Klasör listelenemiyor: ${uri.scheme}');
}
