/// What the page the server served says about itself: null on the phone and
/// on a web build nobody stamped (`flutter run`).
library;

export 'page_env_io.dart' if (dart.library.js_interop) 'page_env_web.dart';
