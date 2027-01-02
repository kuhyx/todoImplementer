/// Keeps a note small: the text of closed work goes, its place stays.
library;

import 'dart:convert';

import 'package:board/src/notes/items.dart';
import 'package:board/src/notes/umbrella.dart';
import 'package:board/src/text.dart';
import 'package:python_compat/python_compat.dart';

final RegExp _keep = pythonRegExp(
  r'^[ \t]*(?:Error-Signature|Reset-Key|done|done_check):',
  ignoreCase: true,
);

/// Whether each copy of a ticket keeps this line.
bool keepLine(String line) => _keep.matchAsPrefix(line) != null;

String _short(String line, int size) =>
    lengthOf(line) <= size ? line : '${stripRight(cut(line, size - 1))}\u2026';

/// The note with its closed sections and tasks emptied in place.
String compact(String body) {
  final found = headed(body);
  final umbrella = isUmbrella(body);
  final Set<int> closed;
  if (umbrella) {
    final kids = children(body);
    // A heading that is no task: the places are not sure.
    if (kids.length != found.length) return body;
    closed = {
      for (final kid in kids)
        if (kid.done) kid.index,
    };
  } else {
    closed = {
      for (final (n, part) in found.indexed)
        if (part.done) n,
    };
  }
  if (closed.isEmpty) return body;
  final lines = body.split('\n');
  final out = <String>[];
  var at = 0;
  for (final (n, part) in found.indexed) {
    out.addAll(lines.sublist(at, part.heading + 1));
    at = part.heading + 1 + part.lines.length;
    if (!closed.contains(n)) {
      out.addAll(part.lines);
      continue;
    }
    final text = part.lines.where((line) => pythonStrip(line).isNotEmpty);
    final kept = umbrella
        ? [
            ...text.take(1),
            ...text
                .skip(1)
                .where((l) => pythonStrip(l).startsWith('Error-Signature:')),
          ]
        : text.where((line) => line.startsWith('closed:')).take(1);
    out.addAll(kept.map((line) => _short(line, 160)));
  }
  return [...out, ...lines.sublist(at)].join('\n');
}

/// The text of a ticket in at most [budget] bytes.
String trimTicket(String text, [int budget = 1200]) {
  int size(String line) => utf8.encode(line).length;
  if (size(text) <= budget) return text;
  final lines = text.split('\n');
  final must = lines.where(keepLine).toList();
  var room = budget - must.fold(0, (sum, line) => sum + size(line) + 1);
  final kept = <String>[];
  for (final line in lines.where((line) => !keepLine(line))) {
    final part = _short(line, 300);
    if (size(part) + 1 > room) {
      kept.add('\u2026');
      break;
    }
    kept.add(part);
    room -= size(part) + 1;
  }
  return pythonStrip([...kept, ...must].join('\n'));
}
