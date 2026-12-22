import 'dart:js_interop';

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
  );
}

/// Loads the page again (a new server build).
void reloadPage() => _location.reload();
