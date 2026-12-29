package com.kuhy.todo_implementer

import android.annotation.TargetApi
import android.app.AlarmManager
import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.os.SystemClock
import android.util.Log
import android.view.View
import android.widget.RemoteViews
import io.flutter.FlutterInjector
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.embedding.engine.dart.DartExecutor
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodChannel
import org.json.JSONException
import org.json.JSONObject

/**
 * The counts and the running tasks on the home screen (DOCS-native-app-widget.md). It never alerts. The app says what
 * it shows (`lib/sync/home_widget.dart`); while the screen is on it asks for that again about once a minute.
 */
@TargetApi(Build.VERSION_CODES.S) // values/widget.xml keeps it off before that
class BoardWidget : AppWidgetProvider() {
    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) {
        draw(context)
        arm(context)
        refresh(context, goAsync())
    }

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != TICK) return super.onReceive(context, intent)
        if (!placed(context)) return
        arm(context)
        refresh(context, goAsync())
    }

    override fun onDisabled(context: Context) {
        context.getSystemService(AlarmManager::class.java).cancel(tick(context))
        WidgetBoard.drop()
    }

    companion object {
        /** The extras of a tap: `card`, `session` or `column`, and which one. */
        const val WHAT = "todoimpl.open"
        const val ID = "todoimpl.id"

        private const val TICK = "com.kuhy.todo_implementer.TICK"
        private const val EVERY_MS = 60_000L
        private const val KEPT = "board"

        /** The counts: the column, its cell and its number. */
        private val counts = listOf(
            Triple("running", R.id.running, R.id.running_count),
            Triple("needs_you", R.id.needs_you, R.id.needs_you_count),
            Triple("done", R.id.done, R.id.done_count),
        )

        private fun prefs(context: Context) = context.getSharedPreferences("widget", Context.MODE_PRIVATE)

        private fun name(context: Context) = ComponentName(context, BoardWidget::class.java)

        /** Whether he has the widget on a home screen. */
        fun placed(context: Context) = Build.VERSION.SDK_INT >= Build.VERSION_CODES.S &&
            AppWidgetManager.getInstance(context).getAppWidgetIds(name(context)).isNotEmpty()

        /** Keeps what the app says; while the app covers the home screen that is all, [draw] follows in onPause. */
        fun show(context: Context, json: String) {
            prefs(context).edit().putString(KEPT, json).apply()
            if (!Push.watched) draw(context)
        }

        fun draw(context: Context) {
            if (placed(context)) AppWidgetManager.getInstance(context).updateAppWidget(name(context), views(context))
        }

        /**
         * Wakes nothing: with the screen off the alarm waits, and fires as he turns the phone on.
         */
        fun arm(context: Context) {
            if (!placed(context)) return
            context.getSystemService(AlarmManager::class.java)
                .set(AlarmManager.ELAPSED_REALTIME, SystemClock.elapsedRealtime() + EVERY_MS, tick(context))
        }

        /** Reads the board again when he can see it, and lets go of [pending] once that is drawn. */
        fun refresh(context: Context, pending: BroadcastReceiver.PendingResult?) {
            // The open app covers it, and gives its board to [show] by itself.
            val seen = !Push.watched && context.getSystemService(PowerManager::class.java).isInteractive
            if (!seen || !placed(context)) pending?.finish() else WidgetBoard.read(context) { pending?.finish() }
        }

        private fun tick(context: Context) = PendingIntent.getBroadcast(
            context, 0, Intent(TICK).setComponent(name(context)),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

        private fun open(context: Context) = Intent(context, MainActivity::class.java)
            .setAction(Intent.ACTION_MAIN)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)

        private fun tap(context: Context, code: Int, intent: Intent, change: Int = PendingIntent.FLAG_IMMUTABLE) =
            PendingIntent.getActivity(context, code, intent, PendingIntent.FLAG_UPDATE_CURRENT or change)

        private fun views(context: Context): RemoteViews {
            val board = parsed(prefs(context).getString(KEPT, null))
            val night = board?.optBoolean("closed") ?: false
            return RemoteViews(context.packageName, R.layout.widget).apply {
                setViewVisibility(R.id.night, if (night) View.VISIBLE else View.GONE)
                setViewVisibility(R.id.day, if (night) View.GONE else View.VISIBLE)
                setOnClickPendingIntent(android.R.id.background, tap(context, 9, open(context)))
                counts.forEachIndexed { i, (column, cell, number) ->
                    setTextViewText(number, board?.optString(column)?.ifEmpty { null } ?: "–")
                    val intent = open(context).putExtra(WHAT, "column").putExtra(ID, column)
                    setOnClickPendingIntent(cell, tap(context, 10 + i, intent))
                }
                setTextViewText(R.id.read, board?.optString("at").orEmpty())
                setEmptyView(R.id.rows, R.id.empty)
                // Mutable: each row adds which task it is.
                setPendingIntentTemplate(R.id.rows, tap(context, 13, open(context), PendingIntent.FLAG_MUTABLE))
                setRemoteAdapter(R.id.rows, rows(context, board))
            }
        }

        private fun rows(context: Context, board: JSONObject?): RemoteViews.RemoteCollectionItems {
            val rows = board?.optJSONArray("rows")
            val items = RemoteViews.RemoteCollectionItems.Builder().setViewTypeCount(1).setHasStableIds(true)
            for (i in 0 until (rows?.length() ?: 0)) {
                val row = rows?.optJSONObject(i) ?: continue
                val step = row.optString("step")
                val view = RemoteViews(context.packageName, R.layout.widget_row)
                view.setTextViewText(R.id.title, row.optString("title"))
                view.setTextViewText(R.id.step, step)
                view.setViewVisibility(R.id.step, if (step.isEmpty()) View.GONE else View.VISIBLE)
                view.setOnClickFillInIntent(
                    R.id.row, Intent().putExtra(WHAT, row.optString("what")).putExtra(ID, row.optString("id")),
                )
                items.addItem(row.optString("id").hashCode().toLong(), view)
            }
            return items.build()
        }

        private fun parsed(json: String?): JSONObject? = try {
            json?.let(::JSONObject)
        } catch (e: JSONException) {
            Log.w("TodoImpl", "a malformed widget board: ${e.message}")
            null
        }
    }
}

/** Who reads the board for the widget: the open app, else an engine of its own with no screen (`widgetMain`). */
object WidgetBoard {
    /** Android gives a broadcast 10 s. */
    private const val LIMIT_MS = 9_000L

    private var app: MethodChannel? = null
    private var own: FlutterEngine? = null
    private var reader: MethodChannel? = null

    /** The app starts: it reads from here on, and [opened] says which tap started it. */
    fun connect(context: Context, messenger: BinaryMessenger, opened: () -> Map<String, String>?): MethodChannel {
        drop()
        return channel(context, messenger, opened).also { app = it }
    }

    fun disconnect() {
        app = null
    }

    fun drop() {
        own?.destroy()
        own = null
        reader = null
    }

    /** Asks for the board as it is now; [done] comes once, with or without an answer. */
    fun read(context: Context, done: () -> Unit) {
        val main = Handler(Looper.getMainLooper())
        var waits = true
        val end = {
            if (waits) {
                waits = false
                done()
            }
        }
        val late = Runnable {
            drop() // the next reads would wait for the one that hangs
            end()
        }
        main.postDelayed(late, LIMIT_MS)
        val answer = object : MethodChannel.Result {
            private fun over() {
                main.removeCallbacks(late)
                end()
            }

            override fun success(result: Any?) = over()

            override fun error(code: String, message: String?, details: Any?) {
                Log.w("TodoImpl", "the widget's board was not read: $message")
                over()
            }

            override fun notImplemented() = over()
        }
        // Dart keeps a call that comes before it listens.
        (app ?: reader ?: start(context.applicationContext)).invokeMethod("refresh", null, answer)
    }

    private fun start(context: Context): MethodChannel {
        val engine = FlutterEngine(context)
        val made = channel(context, engine.dartExecutor.binaryMessenger) { null }
        own = engine
        reader = made
        val code = FlutterInjector.instance().flutterLoader().findAppBundlePath()
        engine.dartExecutor.executeDartEntrypoint(DartExecutor.DartEntrypoint(code, "widgetMain"))
        return made
    }

    private fun channel(context: Context, messenger: BinaryMessenger, opened: () -> Map<String, String>?) =
        MethodChannel(messenger, "todoimpl/widget").apply {
            setMethodCallHandler { call, result ->
                when (call.method) {
                    "show" -> {
                        call.arguments<String>()?.let { BoardWidget.show(context, it) }
                        result.success(null)
                    }
                    "opened" -> result.success(opened())
                    else -> result.notImplemented()
                }
            }
        }
}
