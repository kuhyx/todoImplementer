package com.kuhy.todo_implementer

import android.app.Activity
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.ImageDecoder
import android.net.Uri
import android.os.Build
import android.provider.OpenableColumns
import android.util.Log
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodChannel
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.io.InputStream
import java.util.concurrent.Executors
import java.util.concurrent.Future

/**
 * What other apps share into a new task (DOCS-native-app.md, "You share an image into a new task"). Each share is
 * read once, when it arrives, and waits here until the app has its board and takes it (`sync/share_in.dart`).
 */
class Share(private val activity: Activity) {
    private val reader = Executors.newSingleThreadExecutor()
    private val waiting = ArrayDeque<Future<Map<String, Any?>>>()
    private var channel: MethodChannel? = null

    fun connect(messenger: BinaryMessenger) {
        channel = MethodChannel(messenger, "todoimpl/share").also { channel ->
            channel.setMethodCallHandler { call, result ->
                if (call.method == "take") take(result) else result.notImplemented()
            }
        }
    }

    fun disconnect() {
        channel = null
    }

    fun close() = reader.shutdown()

    /** Reads what [intent] shares and tells the app; any other intent, and one Recents brings back, is no share. */
    fun received(intent: Intent) {
        if (intent.action != Intent.ACTION_SEND && intent.action != Intent.ACTION_SEND_MULTIPLE) return
        if (intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0) return
        waiting.add(reader.submit<Map<String, Any?>> { read(intent) })
        channel?.invokeMethod("shared", null)
    }

    /** Answers the oldest share that waits, once it is read; null when there is none. */
    private fun take(result: MethodChannel.Result) {
        val next = waiting.removeFirstOrNull() ?: return result.success(null)
        reader.execute {
            val share = next.get()
            activity.runOnUiThread { result.success(share) }
        }
    }

    private fun read(intent: Intent): Map<String, Any?> {
        val files = mutableListOf<Map<String, Any>>()
        var text = ""
        var unread = false
        try {
            text = texts(intent).joinToString("\n")
            for (uri in streams(intent)) {
                val file = file(uri)
                if (file == null) unread = true else files.add(file)
            }
        } catch (e: RuntimeException) { // extras of another app that do not unpack
            Log.w("TodoImpl", "a malformed share: ${e.javaClass.simpleName}")
            unread = true
        }
        return mapOf("text" to text, "files" to files, "unread" to unread)
    }

    private fun texts(intent: Intent): List<CharSequence> =
        intent.getCharSequenceExtra(Intent.EXTRA_TEXT)?.let(::listOf)
            ?: intent.getCharSequenceArrayListExtra(Intent.EXTRA_TEXT)
            ?: emptyList()

    @Suppress("DEPRECATION") // the typed calls need Android 13
    private fun streams(intent: Intent): List<Uri> =
        if (intent.action == Intent.ACTION_SEND) {
            listOfNotNull(intent.getParcelableExtra<Uri>(Intent.EXTRA_STREAM))
        } else {
            intent.getParcelableArrayListExtra<Uri>(Intent.EXTRA_STREAM).orEmpty()
        }

    /** The name and the bytes behind [uri]; null when they cannot be read. A path is refused: it could be our own. */
    private fun file(uri: Uri): Map<String, Any>? {
        if (uri.scheme != "content") return null
        return try {
            val image = activity.contentResolver.getType(uri)?.startsWith("image/") == true
            val bytes = (if (image) picture(uri) else null)
                ?: activity.contentResolver.openInputStream(uri)?.use(::bytes)
                ?: return null
            mapOf("name" to name(uri), "bytes" to bytes)
        } catch (e: IOException) {
            unreadable(e)
        } catch (e: RuntimeException) { // SecurityException, or whatever the other app's provider throws
            unreadable(e)
        }
    }

    private fun unreadable(e: Exception): Map<String, Any>? {
        Log.w("TodoImpl", "a shared file cannot be read: ${e.javaClass.simpleName}")
        return null
    }

    /** The picture as Attach makes it (`image_strip.dart`): 1600 px at most, JPEG 80; null when it does not decode. */
    private fun picture(uri: Uri): ByteArray? {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.P) return null
        val bitmap = try {
            ImageDecoder.decodeBitmap(ImageDecoder.createSource(activity.contentResolver, uri)) { decoder, info, _ ->
                decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
                val long = maxOf(info.size.width, info.size.height)
                if (long > SIDE) {
                    decoder.setTargetSize(
                        maxOf(1, info.size.width * SIDE / long),
                        maxOf(1, info.size.height * SIDE / long),
                    )
                }
            }
        } catch (e: IOException) {
            Log.w("TodoImpl", "a shared picture goes as it is: ${e.javaClass.simpleName}")
            return null
        }
        val format = if (bitmap.hasAlpha()) Bitmap.CompressFormat.PNG else Bitmap.CompressFormat.JPEG
        return ByteArrayOutputStream().also { bitmap.compress(format, QUALITY, it) }.toByteArray()
    }

    private fun name(uri: Uri): String =
        activity.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
            ?.use { if (it.moveToFirst()) it.getString(0) else null }
            ?: uri.lastPathSegment.orEmpty()

    /** All of [input], or a little over [MAX]: the app refuses that as too large. */
    private fun bytes(input: InputStream): ByteArray {
        val all = ByteArrayOutputStream()
        val part = ByteArray(64 * 1024)
        while (all.size() <= MAX) {
            val read = input.read(part)
            if (read < 0) break
            all.write(part, 0, read)
        }
        return all.toByteArray()
    }

    private companion object {
        const val SIDE = 1600
        const val QUALITY = 80
        const val MAX = 16 * 1024 * 1024
    }
}
