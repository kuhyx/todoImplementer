/// The browser's notifications for the PC page; none on the phone, which
/// draws its own (`Push.kt`).
library;

export 'desk_alerts_io.dart'
    if (dart.library.js_interop) 'desk_alerts_web.dart';
