package com.kuhy.todo_implementer

import android.content.Intent
import android.os.Bundle
import android.view.KeyEvent
import android.view.MotionEvent
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    private var push: MethodChannel? = null
    private var widget: MethodChannel? = null
    private val share = Share(this)

    /** A restored activity still holds the intent it began with: that share was taken then. */
    override fun onCreate(savedInstanceState: Bundle?) {
        if (savedInstanceState == null) share.received(intent)
        Still.opened(this)
        super.onCreate(savedInstanceState)
    }

    override fun dispatchTouchEvent(event: MotionEvent): Boolean {
        Still.touch()
        return super.dispatchTouchEvent(event)
    }

    override fun dispatchKeyEvent(event: KeyEvent): Boolean {
        Still.touch()
        return super.dispatchKeyEvent(event)
    }

    /** image_picker starts the camera here (Camera.kt). */
    override fun startActivityForResult(intent: Intent, requestCode: Int, options: Bundle?) =
        super.startActivityForResult(Camera.aim(intent, packageManager), requestCode, options)

    override fun onDestroy() {
        share.close()
        super.onDestroy()
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        share.connect(flutterEngine.dartExecutor.binaryMessenger)
        Still.connect(flutterEngine.dartExecutor.binaryMessenger)
        Links.connect(this, flutterEngine.dartExecutor.binaryMessenger)
        widget = WidgetBoard.connect(applicationContext, flutterEngine.dartExecutor.binaryMessenger) {
            picked(intent, first = true)
        }
        push = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "todoimpl/push").also { channel ->
            channel.setMethodCallHandler { call, result ->
                when (call.method) {
                    "client" -> result.success(Push.client(this))
                    "login" -> result.success(Push.login(this, call.arguments<Map<String, String>>().orEmpty()))
                    "tapped" -> result.success(startedByTap())
                    else -> result.notImplemented()
                }
            }
        }
    }

    override fun cleanUpFlutterEngine(flutterEngine: FlutterEngine) {
        push = null
        widget = null
        WidgetBoard.disconnect()
        share.disconnect()
        super.cleanUpFlutterEngine(flutterEngine)
    }

    /** Whether a tap on the notification started the app; true once, and not when Recents brings it back. */
    private fun startedByTap(): Boolean {
        val tap = intent.getBooleanExtra(Push.TAP, false) &&
            intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY == 0
        intent.removeExtra(Push.TAP)
        return tap
    }

    /** What a tap on the widget asks for; null for any other intent. Taken once, as [startedByTap] is. */
    private fun picked(intent: Intent, first: Boolean = false): Map<String, String>? {
        val what = intent.getStringExtra(BoardWidget.WHAT) ?: return null
        val id = intent.getStringExtra(BoardWidget.ID) ?: return null
        intent.removeExtra(BoardWidget.WHAT)
        if (first && intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0) return null
        return mapOf("what" to what, "id" to id)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        if (intent.getBooleanExtra(Push.TAP, false)) push?.invokeMethod("tap", null)
        picked(intent)?.let { widget?.invokeMethod("open", it) }
        share.received(intent)
    }

    /** He looks at the board: what the notification said is on the screen. */
    override fun onResume() {
        super.onResume()
        Still.shown(this, true)
        Push.watched = true
        Push.clear(this)
        BoardWidget.arm(this)
    }

    override fun onPause() {
        Push.watched = false
        Still.shown(this, false)
        BoardWidget.draw(this)
        super.onPause()
    }
}
