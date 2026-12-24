import 'package:flutter/foundation.dart';

/// A page served by the todoImplementer server (`http/static.py` stamps the
/// metas): requests go to its own origin, no relay in between.
@immutable
class PageEnv {
  /// Creates the description.
  const new({
    required this.csrf,
    required this.build,
    this.path = '/',
    this.hash = '',
    this.still = false,
  });

  /// `X-Todoimpl-Token` of every POST.
  final String csrf;

  /// The server build this page belongs to (`/version`).
  final String build;

  /// The URL path it was opened at (`/usage`).
  final String path;

  /// The URL hash without `#` (`task=T12`).
  final String hash;

  /// Whether the server drew the board or the sessions into the page
  /// (`http/still.py`): it is what the reader sees until the app's first frame.
  final bool still;

  /// The same page at [address] (`/usage#t=1`).
  PageEnv at(String address) {
    final cut = address.indexOf('#');
    return PageEnv(
      csrf: csrf,
      build: build,
      path: cut < 0 ? address : address.substring(0, cut),
      hash: cut < 0 ? '' : address.substring(cut + 1),
    );
  }

  /// The shell page [path] names, null for the board.
  String? get page => switch (path.split('/').where((s) => s.isNotEmpty)) {
    final parts when parts.isNotEmpty => parts.first,
    _ => null,
  };

  /// A hash parameter (`task`, `umbrella`), null when absent or empty.
  String? hashValue(String key) {
    try {
      final value = Uri.splitQueryString(hash)[key];
      return value == null || value.isEmpty ? null : value;
    } on Object {
      return null; // a broken escape in a hand-typed link
    }
  }
}
