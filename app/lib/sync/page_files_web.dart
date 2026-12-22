import 'dart:async';
import 'dart:js_interop';
import 'dart:typed_data';

extension type _File(JSObject _) implements JSObject {
  external String get name;
  external JSPromise<JSArrayBuffer> arrayBuffer();
}

extension type _Files(JSObject _) implements JSObject {
  external int get length;
  external _File? item(int index);
}

extension type _Transfer(JSObject _) implements JSObject {
  external _Files get files;
  external JSArray<JSString> get types;
}

extension type _Event(JSObject _) implements JSObject {
  external _Transfer? get clipboardData;
  external _Transfer? get dataTransfer;
  external void preventDefault();
}

@JS('document.addEventListener')
external void _listen(String type, JSFunction fn, bool capture);

@JS('document.removeEventListener')
external void _unlisten(String type, JSFunction fn, bool capture);

/// Hands every file pasted into or dropped on the page to [take]; the
/// returned call stops it. A paste of plain text stays the text field's.
void Function() listenPageFiles(
  Future<void> Function(String name, Uint8List bytes) take,
) {
  Future<void> read(_Files files) async {
    // The list empties when the event ends: hold its files first.
    final held = [for (var i = 0; i < files.length; i++) ?files.item(i)];
    for (final f in held) {
      await take(f.name, (await f.arrayBuffer().toDart).toDart.asUint8List());
    }
  }

  void got(_Event event, _Transfer? from) {
    if (from == null || from.files.length == 0) return;
    event.preventDefault();
    unawaited(read(from.files));
  }

  final paste = ((_Event e) => got(e, e.clipboardData)).toJS;
  final drop = ((_Event e) => got(e, e.dataTransfer)).toJS;
  // Without this the browser opens a dropped file in place of the page.
  final over = ((_Event e) {
    final types = e.dataTransfer?.types.toDart ?? const <JSString>[];
    if (types.any((t) => t.toDart == 'Files')) e.preventDefault();
  }).toJS;
  final all = {'paste': paste, 'drop': drop, 'dragover': over};
  for (final MapEntry(key: type, value: fn) in all.entries) {
    _listen(type, fn, true);
  }
  return () => all.forEach((type, fn) => _unlisten(type, fn, true));
}
