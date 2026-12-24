import 'dart:convert';
import 'dart:js_interop';

extension type _Stream(JSObject _) implements JSObject {
  external _Stream pipeThrough(_Inflate transform);
}

@JS('DecompressionStream')
extension type _Inflate._(JSObject _) implements JSObject {
  external factory(String format);
}

@JS('Blob')
extension type _Blob._(JSObject _) implements JSObject {
  external factory(JSArray<JSAny> parts);
  external _Stream stream();
}

@JS('Response')
extension type _Response._(JSObject _) implements JSObject {
  external factory(_Stream body);
  external JSPromise<JSString> text();
}

/// The value `packs.py` made [z] of: the browser inflates it.
Future<Object?> unpacked(String z) async {
  final body = _Blob([base64Decode(z).toJS as JSAny].toJS).stream();
  final text = await _Response(body.pipeThrough(_Inflate('deflate')))
      .text()
      .toDart;
  return jsonDecode(text.toDart);
}

/// [value] as the text the kept copy stores; plain JSON, as the browser
/// cannot inflate at once when the page starts.
Future<String> keptText(Object? value, {required bool big}) async =>
    jsonEncode(value);

/// What [keptText] made [text] of; a [FormatException] when it is damaged.
Object? keptValue(String text) => jsonDecode(text);
