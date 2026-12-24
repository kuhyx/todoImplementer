/// Unzips what the PC packed for the phone's radio. A web page has no such
/// call without a wait and no radio to save: it reads the plain nodes.
library;

export 'gunzip_io.dart' if (dart.library.js_interop) 'gunzip_web.dart';
