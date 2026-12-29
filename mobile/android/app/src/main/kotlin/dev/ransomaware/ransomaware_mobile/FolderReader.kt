package dev.ransomaware.ransomaware_mobile

import android.content.ContentResolver
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.provider.DocumentsContract
import android.provider.DocumentsContract.Document
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodChannel
import java.io.File
import java.util.UUID
import java.util.concurrent.Executors

class TooLargeException : Exception()

const val MAX_BYTES = 256L * 1024 * 1024 // sunucudaki sınırla aynı

/** Baytları olduğu gibi kopyalar; dosya açılmaz. Sınır aşılırsa yarım kopya silinir. */
fun ContentResolver.copyLimited(uri: Uri, target: File): Long {
    var size = 0L
    val input = openInputStream(uri) ?: throw IllegalStateException("akış yok")
    try {
        input.use { src ->
            target.outputStream().use { out ->
                val buf = ByteArray(64 * 1024)
                while (true) {
                    val n = src.read(buf)
                    if (n < 0) break
                    size += n
                    if (size > MAX_BYTES) throw TooLargeException()
                    out.write(buf, 0, n)
                }
            }
        }
    } catch (e: Exception) {
        target.delete()
        throw e
    }
    return size
}

/**
 * Kullanıcının seçtiği klasörü (`content://`) listeler ve dosyaları tek tek önbelleğe kopyalar.
 *
 * Uygulama yalnızca seçilen klasörü görebilir; genel depolama izni istenmez. Kopyayı, tarama
 * bitince Flutter tarafı siler.
 */
class FolderReader(messenger: BinaryMessenger, private val resolver: ContentResolver, cacheDir: File) {
    private val copies = File(cacheDir, "folder")
    private val io = Executors.newFixedThreadPool(3)
    private val main = Handler(Looper.getMainLooper())

    init {
        copies.deleteRecursively() // yarıda kapanan önceki taramadan kalanlar
        MethodChannel(messenger, "dev.ransomaware/folder").setMethodCallHandler { call, result ->
            val uri = Uri.parse(call.argument<String>("uri") ?: "")
            when (call.method) {
                "list" -> run(result) { list(uri, call.argument<Int>("maxFiles") ?: 500) }
                "copy" -> run(result) { copy(uri) }
                else -> result.notImplemented()
            }
        }
    }

    fun close() = io.shutdown()

    private fun run(result: MethodChannel.Result, work: () -> Any) = io.execute {
        val reply: () -> Unit = try {
            val value = work();
            { result.success(value) }
        } catch (e: TooLargeException) {
            { result.error("too_large", null, null) }
        } catch (e: Exception) {
            { result.error("unreadable", null, null) }
        }
        main.post(reply)
    }

    private fun list(tree: Uri, maxFiles: Int): Map<String, Any> {
        val files = mutableListOf<Map<String, Any>>()
        val pending = ArrayDeque(listOf(DocumentsContract.getTreeDocumentId(tree) to ""))
        val seen = mutableSetOf<String>()
        var unreadable = 0
        while (pending.isNotEmpty()) {
            val (folder, prefix) = pending.removeLast()
            if (!seen.add(folder)) continue
            try {
                val children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, folder)
                val rows = resolver.query(children, COLUMNS, null, null, null)
                    ?: throw IllegalStateException("klasör okunamadı")
                rows.use { c ->
                    while (c.moveToNext()) {
                        val id = c.getString(0)
                        val path = prefix + MainActivity.safeName(c.getString(1))
                        if (c.getString(2) == Document.MIME_TYPE_DIR) {
                            pending.addLast(id to "$path/")
                            continue
                        }
                        if (files.size >= maxFiles) return listing(files, unreadable, true)
                        files += mapOf(
                            "uri" to DocumentsContract.buildDocumentUriUsingTree(tree, id).toString(),
                            "path" to path,
                            "size" to if (c.isNull(3)) 0L else c.getLong(3),
                        )
                    }
                }
            } catch (e: Exception) {
                unreadable++
            }
        }
        return listing(files, unreadable, false)
    }

    private fun listing(files: List<Map<String, Any>>, unreadable: Int, truncated: Boolean) =
        mapOf("files" to files, "unreadable" to unreadable, "truncated" to truncated)

    private fun copy(uri: Uri): String {
        copies.mkdirs()
        val target = File(copies, UUID.randomUUID().toString())
        resolver.copyLimited(uri, target)
        return target.absolutePath
    }

    private companion object {
        val COLUMNS = arrayOf(
            Document.COLUMN_DOCUMENT_ID,
            Document.COLUMN_DISPLAY_NAME,
            Document.COLUMN_MIME_TYPE,
            Document.COLUMN_SIZE,
        )
    }
}
