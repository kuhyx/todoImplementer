package com.kuhy.todo_implementer

import android.content.ContentProvider
import android.content.ContentValues
import android.content.Context
import android.content.pm.PackageManager
import android.database.Cursor
import android.net.Uri
import android.os.Binder
import android.os.Bundle
import android.os.SystemClock
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodChannel

/**
 * An update while the app is in use (kuhy, 2027-01-01: "make it so it updates even if app is in use and it does not
 * break the use"). Android closes an app to replace it, so the store asks for a still moment, puts the new build in
 * and opens it again; the page then comes back where it was (`lib/shell/place.dart`).
 */
object Still {
    /** No touch for this long: he reads, or the phone lies there. */
    private const val READS_MS = 15_000L

    /** Just left: he may only be taking a picture for the app, or come straight back. */
    private const val LEFT_MS = 60_000L

    /** Away for longer, he starts anew, as he does without an update. */
    private const val BACK_MS = 30 * 60_000L

    private const val PREFS = "still"
    private const val FRONT = "front"
    private const val AT = "at"
    private const val BUILD = "build"

    @Volatile private var touched = 0L
    @Volatile private var left = 0L
    @Volatile private var resumed = false

    /** Dart's word: no keyboard is open, and the page can be brought back as it is. */
    @Volatile private var keeps = false

    /** This start follows an update that took the app from him. */
    private var back = false

    /** The window is made, and nothing of this start is noted yet. */
    fun opened(context: Context) {
        val build = context.packageManager.getPackageInfo(context.packageName, 0).lastUpdateTime
        val prefs = prefs(context)
        if (prefs.getLong(BUILD, 0) == build) return
        back = build - prefs.getLong(AT, 0) < BACK_MS
        prefs.edit().putLong(BUILD, build).apply()
    }

    fun connect(messenger: BinaryMessenger) {
        keeps = false // an engine that starts has not said it yet
        MethodChannel(messenger, "todoimpl/place").setMethodCallHandler { call, result ->
            when (call.method) {
                "back" -> {
                    result.success(back)
                    back = false
                }
                "keeps" -> {
                    keeps = call.arguments == true
                    result.success(null)
                }
                else -> result.notImplemented()
            }
        }
    }

    fun touch() {
        touched = SystemClock.elapsedRealtime()
    }

    fun shown(context: Context, now: Boolean) {
        touch()
        if (!now) left = touched
        resumed = now
        note(context, now)
    }

    /** Whether the app may be closed right now. */
    fun ask(context: Context): Bundle {
        val now = SystemClock.elapsedRealtime()
        val front = resumed
        val ok = if (front) keeps && now - touched >= READS_MS else left == 0L || now - left >= LEFT_MS
        when {
            ok && front -> note(context, true)
            // Left behind by a process that was killed on the screen (a crash, an install by adb).
            ok -> prefs(context).edit().putBoolean(FRONT, false).commit()
        }
        return answer(ok).apply { putBoolean(FRONT, front) }
    }

    /** Asked of the new build, before it opens: whether the old one was on the screen to its end. */
    fun wasFront(context: Context): Bundle = answer(!resumed && prefs(context).getBoolean(FRONT, false))

    /** Written at once: an update ends the process with no goodbye. */
    private fun note(context: Context, front: Boolean) {
        prefs(context).edit().putBoolean(FRONT, front).putLong(AT, System.currentTimeMillis()).commit()
    }

    private fun prefs(context: Context) = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    private fun answer(ok: Boolean) = Bundle().apply { putBoolean("ok", ok) }
}

/** The app store's questions, as in Unified and the activity tracker: `<package>.store`. */
class StoreProvider : ContentProvider() {
    override fun onCreate() = true

    override fun call(method: String, arg: String?, extras: Bundle?): Bundle {
        val context = requireNotNull(context)
        val asker = callingPackage // Android checks it against the calling uid.
        if (asker != "com.kuhy.app_store" || context.packageManager.checkSignatures(asker, context.packageName) !=
            PackageManager.SIGNATURE_MATCH
        ) {
            throw SecurityException("only the app store may ask")
        }
        val token = Binder.clearCallingIdentity()
        try {
            return when (method) {
                "still" -> Still.ask(context)
                "front" -> Still.wasFront(context)
                else -> throw IllegalArgumentException(method)
            }
        } finally {
            Binder.restoreCallingIdentity(token)
        }
    }

    override fun query(u: Uri, p: Array<String>?, s: String?, a: Array<String>?, o: String?): Cursor? = null
    override fun getType(uri: Uri): String? = null
    override fun insert(uri: Uri, values: ContentValues?): Uri? = null
    override fun delete(uri: Uri, s: String?, a: Array<String>?) = 0
    override fun update(uri: Uri, v: ContentValues?, s: String?, a: Array<String>?) = 0
}
