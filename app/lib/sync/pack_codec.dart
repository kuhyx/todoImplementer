/// Reads the deflated JSON the PC worker packs (`relay/packs.py`), and
/// writes the kept copy of a node.
library;

export 'pack_codec_io.dart' if (dart.library.js_interop) 'pack_codec_web.dart';
