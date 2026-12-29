package com.kuhy.todo_implementer

import android.content.Intent
import android.os.Bundle
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    private var push: MethodChannel? = null
    private val share = Share(this)

    /** A restored activity still holds the intent it began with: that share was taken then. */
    override fun onCreate(savedInstanceState: Bundle?) {
        if (savedInstanceState == null) share.received(intent)
        super.onCreate(savedInstanceState)
    }

    override fun onDestroy() {
        share.close()
        super.onDestroy()
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        share.connect(flutterEngine.dartExecutor.binaryMessenger)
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

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        if (intent.getBooleanExtra(Push.TAP, false)) push?.invokeMethod("tap", null)
        share.received(intent)
    }

    /** He looks at the board: what the notification said is on the screen. */
    override fun onResume() {
        super.onResume()
        Push.watched = true
        Push.clear(this)
    }

    override fun onPause() {
        Push.watched = false
        super.onPause()
    }
}
