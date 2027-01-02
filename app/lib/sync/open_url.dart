/// Opens a link: in a new browser tab on the PC page, in the browser on the
/// phone.
library;

export 'open_url_io.dart' if (dart.library.js_interop) 'open_url_web.dart';
