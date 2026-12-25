import com.android.build.api.variant.ResValue
import groovy.json.JsonSlurper
import java.util.Properties

plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

// Release signing key, kept out of the repo. CI writes key.properties from
// repository secrets; locally the file is absent and the build falls back to
// the debug key so `flutter run --release` still works. Every release APK is
// signed with the one shared key, so updates install over each other instead
// of forcing an uninstall.
val keystoreProperties = Properties().apply {
    val f = rootProject.file("key.properties")
    if (f.exists()) f.inputStream().use { load(it) }
}

// The Firebase ids behind the notifications (Push.kt), by package: `python -m todoimpl.relay.fcm_app` writes the
// file. FirebaseInitProvider reads these four resources by itself; an empty app id means no Firebase, so a build
// without the file runs as before and gets no notifications.
val fcmFile = File(System.getProperty("user.home"), ".config/todoImplementer/fcm-app.json")
val fcmText: String? = providers.fileContents(layout.projectDirectory.file(fcmFile.path)).asText.orNull
if (fcmText == null) logger.warn("w: no $fcmFile: this build gets no notifications")

fun fcmId(applicationId: String, name: String): String {
    val all = fcmText?.let { JsonSlurper().parseText(it) as Map<*, *> } ?: return ""
    val app = (all["apps"] as Map<*, *>)[applicationId] as Map<*, *>? ?: return ""
    return (app[name] ?: all[name]).toString()
}

androidComponents {
    onVariants { variant ->
        val ids = mapOf(
            "google_app_id" to "app_id",
            "google_api_key" to "api_key",
            "gcm_defaultSenderId" to "sender_id",
            "project_id" to "project_id",
        )
        for ((resource, name) in ids) {
            variant.resValues.put(
                variant.makeResValueKey("string", resource),
                variant.applicationId.map { ResValue(fcmId(it, name)) },
            )
        }
    }
}

android {
    namespace = "com.kuhy.todo_implementer"
    // Pinned above `flutter.compileSdkVersion` (36 on Flutter 3.47.2):
    // flutter_secure_storage 11.0.0, which arrives with crdt_sync_flutter
    // v0.3.1, publishes AAR metadata demanding API 37 or later. That in
    // turn needs AGP > 9.1.0, which needs Gradle >= 9.5.0 -- see
    // settings.gradle.kts and gradle-wrapper.properties.
    compileSdk = 37
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        resValues = true
    }

    lint {
        checkReleaseBuilds = false
    }

    defaultConfig {
        applicationId = "com.kuhy.todo_implementer"
        minSdk = flutter.minSdkVersion
        targetSdk = flutter.targetSdkVersion
        // Uses the version code from pubspec.yaml. When using split APKs, 1000 * ABI_VERSION
        // is added automatically by Flutter. (https://developer.android.com/studio/build/configure-apk-splits#configure-APK-versions)
        // You can force using the value of versionCode by specifying the `-P force-version-code-ignoring-abi=true`
        // flag during build.
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    signingConfigs {
        if (keystoreProperties.getProperty("storeFile") != null) {
            create("release") {
                storeFile = file(keystoreProperties.getProperty("storeFile"))
                storePassword = keystoreProperties.getProperty("storePassword")
                keyAlias = keystoreProperties.getProperty("keyAlias")
                keyPassword = keystoreProperties.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            // Falls back to the debug key only when key.properties is absent
            // (a fresh clone or a local run), so `flutter run --release` works.
            signingConfig = signingConfigs.findByName("release")
                ?: signingConfigs.getByName("debug")
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

flutter {
    source = "../.."
}

dependencies {
    // Push.kt. No google-services plugin: the ids come from kuhy's config folder (above).
    implementation("com.google.firebase:firebase-messaging:26.0.3")
}

// The Dart compile runs beside R8 and packaging: about 15 s off a release build.
apply(from = rootProject.file("flutter_worker.gradle"))
