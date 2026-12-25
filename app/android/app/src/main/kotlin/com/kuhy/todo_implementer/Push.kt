package com.kuhy.todo_implementer

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import com.google.firebase.FirebaseApp
import com.google.firebase.messaging.FirebaseMessaging
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import io.flutter.plugin.common.MethodChannel

/** The phone's end of the board's pings (DOCS-native-app-relay-fcm.md). */
object Push {
    /** Ids are versioned: Android keeps a channel's first settings, so a change means a new id. */
    private const val CHANNEL = "attention_v1"
    private const val ID = 1

    /** The extra of a tap on the notification. */
    const val TAP = "todoimpl.tap"

    /** The board is on the screen, so it says by itself what changed. */
    @Volatile
    var watched = false

    /** Firebase gave this install a new token while the app runs. */
    @Volatile
    var onToken: (() -> Unit)? = null

    private fun manager(context: Context) = context.getSystemService(NotificationManager::class.java)

    /**
     * What presence/clients says about this install. `fcm` is null when he turned notifications off or the build has
     * no Firebase ids; a token Firebase cannot give now is an error, so the one the PC knows stays.
     */
    fun client(context: Context, result: MethodChannel.Result) {
        val info = context.packageManager.getPackageInfo(context.packageName, 0)
        val node = mapOf("app" to info.versionName, "build" to info.longVersionCode)
        if (FirebaseApp.getApps(context).isEmpty() || !manager(context).areNotificationsEnabled()) {
            return result.success(node + ("fcm" to null))
        }
        FirebaseMessaging.getInstance().token.addOnCompleteListener { task ->
            if (task.isSuccessful) {
                result.success(node + ("fcm" to task.result))
            } else {
                result.error("token", task.exception?.toString(), null)
            }
        }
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

class PushService : FirebaseMessagingService() {
    override fun onMessageReceived(message: RemoteMessage) {
        // The PC sends news with high priority and a correction with normal (`relay/fcm.py`).
        val quiet = message.originalPriority != RemoteMessage.PRIORITY_HIGH
        if (!Push.watched) Push.show(this, message.data, quiet)
    }

    override fun onNewToken(token: String) {
        Push.onToken?.invoke()
    }
}
