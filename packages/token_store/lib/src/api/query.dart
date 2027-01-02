/// Reads a query string as Python's `urllib.parse` does.
library;

import 'dart:convert';

/// `unquote(text)`: a broken escape stays as it is.
String unquote(String text) {
  final bytes = <int>[];
  final source = utf8.encode(text);
  for (var at = 0; at < source.length; at++) {
    final code = source[at] == 0x25 && at + 2 < source.length
        ? _byte(source[at + 1], source[at + 2])
        : null;
    bytes.add(code ?? source[at]);
    if (code != null) at += 2;
  }
  return utf8.decode(bytes, allowMalformed: true);
}

int? _byte(int high, int low) {
  final (first, second) = (_digit(high), _digit(low));
  return first == null || second == null ? null : first * 16 + second;
}

int? _digit(int unit) => switch (unit) {
  >= 0x30 && <= 0x39 => unit - 0x30,
  >= 0x41 && <= 0x46 => unit - 0x41 + 10,
  >= 0x61 && <= 0x66 => unit - 0x61 + 10,
  _ => null,
};

/// `parse_qs(raw)`: all values of each name, in order.
Map<String, List<String>> parseQuery(String raw, {bool keepsBlank = false}) {
  final out = <String, List<String>>{};
  for (final part in raw.split('&')) {
    if (part.isEmpty) continue;
    final sign = part.indexOf('=');
    final value = sign < 0 ? '' : part.substring(sign + 1);
    if (value.isEmpty && !keepsBlank) continue;
    final name = sign < 0 ? part : part.substring(0, sign);
    (out[_plain(name)] ??= []).add(_plain(value));
  }
  return out;
}

String _plain(String text) => unquote(text.replaceAll('+', ' '));
