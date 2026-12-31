package com.kuhy.todo_implementer

import android.content.Intent
import android.content.pm.PackageManager
import android.provider.MediaStore

/**
 * Photos through kuhy's own camera (`foss-phone-suite/camera`). Since Android 11 a photo request that names no
 * app reaches preinstalled cameras only, and his Google Camera is off: image_picker found "no camera" (19902e26-0).
 */
object Camera {
    private const val OWN = "com.kuhy.camera"

    /** [intent], sent to his camera when it asks for a photo and that app is there; else unchanged. */
    fun aim(intent: Intent, packages: PackageManager): Intent {
        if (intent.action != MediaStore.ACTION_IMAGE_CAPTURE || intent.`package` != null) return intent
        val own = Intent(intent).setPackage(OWN)
        return if (own.resolveActivity(packages) == null) intent else own
    }
}
