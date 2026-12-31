/// Where the Notes page keeps its notes: one file on the phone, nothing in
/// the browser, whose server is on the same PC.
library;

export 'archive_store_io.dart'
    if (dart.library.js_interop) 'archive_store_web.dart';
