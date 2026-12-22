/// Files pasted into or dropped on the PC page; none on the phone, where the
/// keyboard hands images to the box itself.
library;

export 'page_files_io.dart' if (dart.library.js_interop) 'page_files_web.dart';
