import 'dart:js_interop';
import 'dart:js_interop_unsafe';
import 'dart:ui_web' as ui_web;

import 'package:todo_implementer/sync/page_address.dart';
import 'package:todo_implementer/sync/page_env_base.dart';

export 'package:todo_implementer/sync/page_env_base.dart';

extension type _Element(JSObject _) implements JSObject {
  external String? getAttribute(String name);
}

extension type _Location(JSObject _) implements JSObject {
  external String get pathname;
  external String get hash;
  external void reload();
}

@JS('document.querySelector')
external _Element? _query(String selector);

extension type _History(JSObject _) implements JSObject {
  external void pushState(JSAny? state, String unused, String url);
  external void replaceState(JSAny? state, String unused, String url);
}

@JS('history')
external _History get _history;

@JS('addEventListener')
external void _on(String event, JSFunction handler);

@JS('document.title')
external set _title(String name);

@JS('location')
external _Location get _location;

String? _meta(String name) =>
    _query('meta[name="$name"]')?.getAttribute('content');

/// The serving page, null when no server stamped it.
PageEnv? get pageEnv {
  final csrf = _meta('todoimpl-csrf');
  if (csrf == null || csrf.isEmpty) return null;
  final hash = _location.hash;
  return PageEnv(
    csrf: csrf,
    build: _meta('todoimpl-build') ?? '',
    path: _location.pathname,
    hash: hash.startsWith('#') ? hash.substring(1) : hash,
    still: _query('#still') != null,
  );
}

@JS('todoimplEarly')
external JSObject? get _early;

/// The body `web/index.html` read ahead from [target], once; null when it
/// read none, a null body when that read failed.
Future<String?>? takeEarly(String target) {
  final early = _early;
  final found = early?.getProperty<JSPromise<JSString?>?>(target.toJS);
  if (early == null || found == null) return null;
  early.delete(target.toJS);
  return found.toDart.then((text) => text?.toDart);
}

/// Loads the page again (a new server build).
void reloadPage() => _location.reload();

@JS('todoimplHeld')
external set _held(JSPromise until);

/// Keeps the page's own picture and loader until [drawn]: the engine sends
/// `flutter-first-frame` after the first build, also when the app held that
/// frame back and the screen is still empty. The canvas gets the drawn frame a
/// moment later and stands over the picture, so 0.1 s too long is not seen.
void holdPage(Future<void> drawn) => _held = drawn
    .then((_) => Future<void>.delayed(const Duration(milliseconds: 100)))
    .toJS;

@JS('todoimplRenew')
external JSFunction? get _renew;

@JS('todoimplNew')
external JSBoolean? get _new;

/// Gets the server's newest app into the browser's cache (`web/index.html`),
/// so the reload after it downloads nothing. A page without a release and a
/// failed download end at once: the reload then loads what it needs itself.
Future<void> renewPage() async {
  try {
    await (_renew?.callAsFunction() as JSPromise?)?.toDart;
  } on Object {
    return;
  }
}

/// Whether the page started an app the browser already held, and the newest
/// one is there now.
bool pageRenewed() => _new?.toDart ?? false;

/// The address bar of the serving page, null when no server stamped it.
/// Flutter's own handling of the URL is turned off: it wrote its route name
/// (`/`) over the card's hash.
AddressBar? openAddressBar() {
  if (pageEnv == null) return null;
  ui_web.urlStrategy = null;
  return _BrowserBar();
}

class _BrowserBar implements AddressBar {
  @override
  String get current => '${_location.pathname}${_location.hash}';

  @override
  void push(String address) => _history.pushState(null, '', address);

  @override
  void replace(String address) => _history.replaceState(null, '', address);

  @override
  void listen(void Function(String address) onMove) =>
      _on('popstate', ((JSAny _) => onMove(current)).toJS);

  @override
  set title(String name) => _title = name;
}
