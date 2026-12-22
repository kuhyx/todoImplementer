/// Opens a link in a new browser tab; nothing on the phone, whose pages hold
/// no such link.
library;

export 'open_url_io.dart' if (dart.library.js_interop) 'open_url_web.dart';
