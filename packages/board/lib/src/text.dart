/// The small text calls of Python that `python_compat` does not have.
library;

import 'package:python_compat/python_compat.dart';

/// Python's `text.lstrip()`.
String stripLeft(String text) {
  final kept = pythonStrip('$text|');
  return kept.substring(0, kept.length - 1);
}

/// Python's `text.rstrip()`.
String stripRight(String text) => pythonStrip('|$text').substring(1);

/// Python's `len(text)`: letters, not code units.
int lengthOf(String text) => text.runes.length;

/// Python's `text[:size]`.
String cut(String text, int size) =>
    text.length <= size ? text : String.fromCharCodes(text.runes.take(size));

/// Python's `text.removesuffix(end)`.
String withoutEnd(String text, String end) =>
    end.isNotEmpty && text.endsWith(end)
    ? text.substring(0, text.length - end.length)
    : text;
