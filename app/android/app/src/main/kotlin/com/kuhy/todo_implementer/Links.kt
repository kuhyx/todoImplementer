package com.kuhy.todo_implementer

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodChannel

/** A link in one of Claude's replies, in his browser (`sync/open_url_io.dart`). */
object Links {
    fun connect(activity: Activity, messenger: BinaryMessenger) {
        MethodChannel(messenger, "todoimpl/link").setMethodCallHandler { call, result ->
            when (call.method) {
                "open" -> result.success(open(activity, call.arguments<String>().orEmpty()))
                else -> result.notImplemented()
            }
        }
    }

    /** False for what is no web page, and when no app opens one. */
    private fun open(activity: Activity, url: String): Boolean {
        val page = Uri.parse(url).normalizeScheme()
        if (page.scheme != "https" && page.scheme != "http") return false
        return try {
            activity.startActivity(Intent(Intent.ACTION_VIEW, page))
            true
        } catch (_: ActivityNotFoundException) {
            false
        }
    }
}
