package com.kuhy.todo_implementer

import android.content.Intent
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    private var push: MethodChannel? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        push = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "todoimpl/push").also { channel ->
            channel.setMethodCallHandler { call, result ->
                when (call.method) {
                    "client" -> Push.client(this, result)
                    else -> result.notImplemented()
                }
            }
            Push.onToken = { runOnUiThread { channel.invokeMethod("token", null) } }
        }
    }

    override fun cleanUpFlutterEngine(flutterEngine: FlutterEngine) {
        Push.onToken = null
        push = null
        super.cleanUpFlutterEngine(flutterEngine)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        // A tap that starts the app needs no word: it opens on the board's Needs you column.
        if (intent.getBooleanExtra(Push.TAP, false)) push?.invokeMethod("tap", null)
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
