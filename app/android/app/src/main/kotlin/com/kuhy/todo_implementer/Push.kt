package com.kuhy.todo_implementer

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.util.Log
import org.json.JSONException
import org.json.JSONObject

/** The phone's end of the board's pings (DOCS-native-app-relay-wake.md). */
object Push {
    /** Ids are versioned: Android keeps a channel's first settings, so a change means a new id. */
    private const val CHANNEL = "attention_v1"
    private const val ID = 1

    /** The extra of a tap on the notification. */
    const val TAP = "todoimpl.tap"

    /** The board is on the screen, so it says by itself what changed. */
    @Volatile
    var watched = false

    private fun manager(context: Context) = context.getSystemService(NotificationManager::class.java)

    /** What presence/clients says about this install; `notify` is false while he keeps notifications off. */
    fun client(context: Context): Map<String, Any?> {
        val info = context.packageManager.getPackageInfo(context.packageName, 0)
        return mapOf(
            "app" to info.versionName,
            "build" to info.longVersionCode,
            "notify" to manager(context).areNotificationsEnabled(),
        )
    }

    /**
     * Hands app-store the sign-in it reads the pings with (`api_key`, `database_url`, `refresh_token`). False when
     * it did not take it: not installed, a version without the service, or signed with another key.
     */
    fun login(context: Context, extras: Map<String, String>): Boolean {
        val service = Intent("com.kuhy.action.LOGIN")
            .setComponent(ComponentName("com.kuhy.app_store", "com.kuhy.app_store.WakeService"))
        extras.forEach { (key, value) -> service.putExtra(key, value) }
        return try {
            context.startForegroundService(service) != null
        } catch (e: RuntimeException) { // SecurityException, or Android allows no start now
            Log.w("TodoImpl", "app-store did not take the sign-in: ${e.javaClass.simpleName}")
            false
        }
    }

    /**
     * Notes that the ping `data` arrived. Null when it is malformed or not newer than the last one; else whether it
     * brings news he has not heard of: news itself, or a correction that took the place of news this phone missed.
     */
    fun received(context: Context, data: Map<String, String>): Boolean? {
        val at = data["at"]?.toLongOrNull() ?: return null
        val seen = context.getSharedPreferences("wake", Context.MODE_PRIVATE)
        if (at <= seen.getLong("at", 0)) return null
        val known = seen.getLong("news", 0)
        val news = data["news"]?.toLongOrNull() ?: 0
        seen.edit().putLong("at", at).putLong("news", maxOf(known, news)).apply()
        return data["quiet"] != "1" || news > known
    }

    fun clear(context: Context) = manager(context).cancel(ID)

    /**
     * One notification with the counts as they are now; a new ping takes its place and sounds again. A `quiet` one
     * (something stopped waiting) only corrects the notification that is there.
     */
    fun show(context: Context, data: Map<String, String>, quiet: Boolean) {
        if (quiet && manager(context).activeNotifications.none { it.id == ID }) return
        val counts = listOf("needs_you" to "❓", "finished" to "✅", "failed" to "❌")
            .mapNotNull { (key, glyph) -> data[key]?.toIntOrNull()?.takeIf { it > 0 }?.let { glyph to it } }
        if (counts.isEmpty()) return clear(context)
        manager(context).createNotificationChannel(
            NotificationChannel(CHANNEL, "Needs you, finished", NotificationManager.IMPORTANCE_HIGH),
        )
        val open = Intent(context, MainActivity::class.java)
            .setAction(Intent.ACTION_MAIN)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            .putExtra(TAP, true)
        val tap = PendingIntent.getActivity(
            context, 0, open, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        manager(context).notify(
            ID,
            Notification.Builder(context, CHANNEL)
                .setSmallIcon(R.drawable.ic_ping)
                .setColor(context.getColor(R.color.ic_launcher_background))
                .setContentTitle(counts.joinToString("   ") { (glyph, count) -> "$glyph $count" })
                .setNumber(counts.sumOf { it.second })
                .setCategory(Notification.CATEGORY_STATUS)
                .setAutoCancel(true)
                .setOnlyAlertOnce(quiet)
                .setContentIntent(tap)
                .build(),
        )
    }
}

/** App-store hands over the new state of this app's node (`relay/wake.py`), also while the app is not running. */
class WakeReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != "com.kuhy.action.WAKE") return
        val data = strings(intent.getStringExtra("data")) ?: return
        val loud = Push.received(context, data) ?: return
        if (Push.watched) return
        Push.show(context, data, quiet = !loud)
        BoardWidget.refresh(context, goAsync())
    }

    private fun strings(json: String?): Map<String, String>? = try {
        json?.let(::JSONObject)?.let { all -> all.keys().asSequence().associateWith(all::getString) }
    } catch (e: JSONException) {
        Log.w("TodoImpl", "a malformed wake-up: ${e.message}")
        null
    }
}
