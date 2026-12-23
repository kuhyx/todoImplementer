/// The web build's draft images: in the browser's Cache storage, which takes
/// hundreds of MB; the preferences (about 5 MB) lost a few screenshots.
library;

import 'dart:js_interop';

import 'package:flutter/foundation.dart';
import 'package:todo_implementer/ui/board/draft_images_base.dart';

export 'package:todo_implementer/ui/board/draft_images_base.dart';

@JS('Response')
extension type _Response._(JSObject _) implements JSObject {
  external factory(JSAny body);
  external JSPromise<JSArrayBuffer> arrayBuffer();
}

extension type _Cache(JSObject _) implements JSObject {
  external JSPromise<JSAny?> put(String url, _Response reply);
  external JSPromise<_Response?> match(String url);
  external JSPromise<JSBoolean> delete(String url);
}

extension type _Caches(JSObject _) implements JSObject {
  external JSPromise<_Cache> open(String name);
}

@JS('caches')
external _Caches? get _caches; // none on a page that is not a secure context

/// The store this platform uses.
DraftImages platformDraftImages([String name = 'newtask-draft']) =>
    _caches == null ? PrefsDraftImages(name: name) : CacheDraftImages(name);

/// Image N of the draft as the cached reply `/draft/<N>` of its own cache.
class CacheDraftImages implements DraftImages {
  /// The store of the draft [name].
  new(this.name);

  /// The cache's name.
  final String name;

  Future<void> _last = Future.value(); // one save after another

  Future<_Cache> _open() => _caches!.open(name).toDart;

  @override
  Future<List<Uint8List>> load() async {
    final found = <Uint8List>[];
    try {
      final cache = await _open();
      while (true) {
        final reply = await cache.match('/draft/${found.length}').toDart;
        if (reply == null) break;
        found.add((await reply.arrayBuffer().toDart).toDart.asUint8List());
      }
    } on Object catch (e) {
      debugPrint('TodoImpl: DRAFT IMAGES UNREADABLE in $name: $e');
    }
    return found;
  }

  @override
  Future<void> save(List<Uint8List> images) =>
      _last = _last.then((_) => _save(images));

  Future<void> _save(List<Uint8List> images) async {
    try {
      final cache = await _open();
      for (final (i, bytes) in images.indexed) {
        await cache.put('/draft/$i', _Response(bytes.toJS)).toDart;
      }
      var extra = images.length;
      while ((await cache.delete('/draft/$extra').toDart).toDart) {
        extra++;
      }
    } on Object catch (e) {
      // Blocked or full: the images live in the page only.
      debugPrint('TodoImpl: DRAFT IMAGES NOT KEPT in $name: $e');
    }
  }
}
