import 'dart:convert';
import 'dart:io' show ZLibDecoder, ZLibEncoder;
import 'dart:isolate';

/// Up to this many characters the work is shorter than starting an isolate.
const _inline = 32768;

final Converter<List<int>, Object?> _bytesToJson = utf8.decoder.fuse(
  json.decoder,
);

/// The value `packs.py` made [z] of.
Future<Object?> unpacked(String z) async =>
    z.length <= _inline ? keptValue(z) : await Isolate.run(() => keptValue(z));

/// [value] as the text the kept copy stores; a big one is made off the
/// screen's thread.
Future<String> keptText(Object? value, {required bool big}) async =>
    big ? await Isolate.run(() => _text(value)) : _text(value);

String _text(Object? value) =>
    base64Encode(ZLibEncoder().convert(JsonUtf8Encoder().convert(value)));

/// What [keptText] made [text] of; a [FormatException] when it is damaged.
Object? keptValue(String text) =>
    _bytesToJson.convert(ZLibDecoder().convert(base64Decode(text)));
