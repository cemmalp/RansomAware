package dev.ransomaware.ransomaware_mobile

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.OpenableColumns
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.File
import java.util.concurrent.Executors

/**
 * Başka uygulamalardan (WhatsApp, e-posta, Dosyalar…) "Paylaş" ile gelen dosyayı alır.
 *
 * Dosya açılmaz ve çalıştırılmaz: baytları uygulamanın önbelleğine kopyalanır ve yolu Flutter
 * tarafına verilir. Önbellekte her zaman yalnızca son paylaşılan dosya tutulur.
 */
class MainActivity : FlutterActivity() {
    private var channel: MethodChannel? = null
    private var pending: Map<String, Any>? = null
    private var nextId = 0L
    private val io = Executors.newSingleThreadExecutor()

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        channel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, CHANNEL).also {
            it.setMethodCallHandler { call, result ->
                if (call.method == "takeShared") {
                    result.success(pending)
                    pending = null
                } else {
                    result.notImplemented()
                }
            }
        }
        handle(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handle(intent)
    }

    override fun onDestroy() {
        io.shutdown()
        super.onDestroy()
    }

    private fun handle(intent: Intent?) {
        if (intent?.action != Intent.ACTION_SEND) return
        val uri = streamOf(intent)
        // Aynı paylaşım, etkinlik yeniden oluşturulunca ikinci kez işlenmesin.
        intent.action = null
        intent.removeExtra(Intent.EXTRA_STREAM)
        val id = ++nextId
        if (uri == null) {
            deliver(mapOf("id" to id, "error" to "Yalnızca dosya paylaşılabilir; bağlantı veya metin taranamaz."))
            return
        }
        io.execute {
            val event = try {
                copyToCache(uri) + ("id" to id)
            } catch (e: TooLargeException) {
                mapOf("id" to id, "error" to "Dosya çok büyük (en fazla ${MAX_BYTES / (1024 * 1024)} MB).")
            } catch (e: Exception) {
                mapOf("id" to id, "error" to "Paylaşılan dosya okunamadı.")
            }
            runOnUiThread { deliver(event) }
        }
    }

    /** Flutter hazırsa hemen iletir; değilse Flutter açılınca ``takeShared`` ile alır. */
    private fun deliver(event: Map<String, Any>) {
        pending = event
        channel?.invokeMethod("shared", event, object : MethodChannel.Result {
            override fun success(result: Any?) {
                if (pending === event) pending = null
            }
            override fun error(code: String, message: String?, details: Any?) {}
            override fun notImplemented() {}
        })
    }

    private fun streamOf(intent: Intent): Uri? =
        if (Build.VERSION.SDK_INT >= 33) {
            intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
        } else {
            @Suppress("DEPRECATION")
            intent.getParcelableExtra(Intent.EXTRA_STREAM)
        }

    private fun copyToCache(uri: Uri): Map<String, Any> {
        val name = safeName(displayName(uri))
        val dir = File(cacheDir, "shared")
        dir.deleteRecursively()
        dir.mkdirs()
        val target = File(dir, name)
        var size = 0L
        val input = contentResolver.openInputStream(uri) ?: throw IllegalStateException("akış yok")
        input.use { src ->
            target.outputStream().use { out ->
                val buf = ByteArray(64 * 1024)
                while (true) {
                    val n = src.read(buf)
                    if (n < 0) break
                    size += n
                    if (size > MAX_BYTES) {
                        out.close()
                        target.delete()
                        throw TooLargeException()
                    }
                    out.write(buf, 0, n)
                }
            }
        }
        return mapOf("path" to target.absolutePath, "name" to name, "size" to size)
    }

    private fun displayName(uri: Uri): String? = try {
        contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
            ?.use { c -> if (c.moveToFirst()) c.getString(0) else null }
    } catch (e: Exception) {
        null
    } ?: uri.lastPathSegment

    private class TooLargeException : Exception()

    companion object {
        private const val CHANNEL = "dev.ransomaware/share"
        private const val MAX_BYTES = 256L * 1024 * 1024 // sunucudaki sınırla aynı

        /** Gönderen uygulamanın verdiği addan yol parçalarını ve görünmez karakterleri atar. */
        fun safeName(raw: String?): String {
            val base = (raw ?: "").substringAfterLast('/').substringAfterLast('\\')
            val clean = base.filter { !Character.isISOControl(it) && Character.getType(it) != Character.FORMAT.toInt() }
                .trim().take(120)
            return if (clean.isEmpty() || clean == "." || clean == "..") "paylasilan-dosya" else clean
        }
    }
}
