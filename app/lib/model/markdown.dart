/// The markdown that Claude writes in a reply, as blocks to draw: bold,
/// italics, inline code, links, headings, lists and code blocks. Any other
/// mark (a table, a quote, `_` around a word, as in `__init__`) stays as it
/// was written, so no character of a reply is ever lost.
library;

import 'dart:convert';

import 'package:flutter/foundation.dart';

/// A stretch of text in one look.
@immutable
class MdRun {
  /// Creates a run.
  const new(
    this.text, {
    this.bold = false,
    this.italic = false,
    this.code = false,
    this.url,
  });

  /// The words, without their marks.
  final String text;

  /// `**text**`.
  final bool bold;

  /// `*text*`.
  final bool italic;

  /// Between backticks.
  final bool code;

  /// The web page it opens.
  final String? url;
}

/// What a block is.
enum MdKind {
  /// Lines of text, which break where Claude broke them.
  text,

  /// `# text`.
  heading,

  /// An item of a list, with its [MdBlock.marker].
  item,

  /// Between two lines of three backticks.
  code,
}

/// A part of a reply that stands on lines of its own.
@immutable
class MdBlock {
  /// Creates a block.
  const new(this.kind, this.runs, {this.depth = 0, this.marker = ''});

  /// What it is.
  final MdKind kind;

  /// Its text; of a code block the one run that holds the code.
  final List<MdRun> runs;

  /// How many list items it lies in.
  final int depth;

  /// item: a bullet, or the number as written.
  final String marker;
}

final _fence = RegExp(r'^(\s*)(`{3,}|~{3,})[^`]*$');
final _heading = RegExp(r'^ {0,3}#{1,6}\s+(.+?)(?:\s+#+)?\s*$');
final _item = RegExp(r'^(\s*)([-*+•]|\d{1,9}[.)])\s+(.*)$');

/// The blocks of [source], in order.
List<MdBlock> parseMarkdown(String source) {
  final blocks = <MdBlock>[];
  // The indent of each list item that the line read now may lie in.
  final items = <int>[];
  final lines = <String>[];
  var kind = MdKind.text;
  var depth = 0;
  var marker = '';

  void flush() {
    if (lines.isEmpty) return;
    final runs = _runs(lines.join('\n'), bold: kind == MdKind.heading);
    blocks.add(MdBlock(kind, runs, depth: depth, marker: marker));
    lines.clear();
  }

  void start(MdKind next, int indent, String line, [String mark = '']) {
    flush();
    while (items.isNotEmpty && items.last >= indent) {
      items.removeLast();
    }
    kind = next;
    depth = items.length;
    marker = mark;
    lines.add(line);
  }

  final all = const LineSplitter().convert(source);
  for (var i = 0; i < all.length; i++) {
    final line = all[i];
    final indent = _indent(line);
    if (line.trim().isEmpty) {
      flush();
    } else if (_fence.firstMatch(line) case final open?) {
      final code = <String>[];
      // A reply that is still being written has no closing line yet.
      while (++i < all.length && !_closes(all[i], open[2]!)) {
        code.add(_outdent(all[i], open[1]!.length));
      }
      start(MdKind.code, indent, '');
      lines.clear();
      final run = MdRun(code.join('\n'), code: true);
      blocks.add(MdBlock(MdKind.code, [run], depth: depth));
    } else if (_heading.firstMatch(line) case final m?) {
      start(MdKind.heading, indent, m[1]!);
      flush();
    } else if (_item.firstMatch(line) case final m?) {
      final mark = m[2]!;
      start(MdKind.item, indent, m[3]!, mark.length > 1 ? mark : '•');
      items.add(indent);
    } else if (lines.isEmpty) {
      start(MdKind.text, indent, line);
      if (depth > 0) lines.last = line.trimLeft();
    } else {
      lines.add(kind == MdKind.item || depth > 0 ? line.trimLeft() : line);
    }
  }
  flush();
  return blocks;
}

int _indent(String line) {
  var width = 0;
  for (final unit in line.codeUnits) {
    if (unit != 0x20 && unit != 0x09) break;
    width += unit == 0x09 ? 4 : 1;
  }
  return width;
}

bool _closes(String line, String open) {
  final end = line.trim();
  return end.length >= open.length && end == open[0] * end.length;
}

/// [line] without the indent that its whole code block has in a list.
String _outdent(String line, int by) {
  final own = line.length - line.trimLeft().length;
  return line.substring(own < by ? own : by);
}

/// Each mark inside a line. Bold and italics do not end inside inline code,
/// and a path such as `lib/**/x` or `*.dart` holds none.
final _mark = RegExp(
  r'\\(?<plain>[!-/:-@\[-`{-~])'
  r'|(?<!`)(?<ticks>`+)(?!`)(?<code>[\s\S]+?)(?<!`)\k<ticks>(?!`)'
  r'|(?<![*/])\*\*(?=\S)(?<bold>(?:`[^`]*`|[^`])+?)(?<=\S)\*\*(?!\*)'
  r'|(?<![*\w/])\*(?=[^\s*])(?<italic>(?:`[^`]*`|[^`])+?)(?<=[^\s*])\*(?![*\w])'
  r'|!?\[(?<label>(?:`[^`]*`|[^\[\]`])+)\]'
  r'\(<?(?<target>[^\s()<>]+(?:\([^\s()<>]*\)[^\s()<>]*)*)>?(?:\s+"[^"]*")?\)'
  r'|<(?<auto>https?://[^\s<>]+)>'
  r'|(?<bare>https?://(?:\([^\s()<>`"]*\)|[^\s()<>`"*])+)',
);

final _web = RegExp('^https?://', caseSensitive: false);

/// What ends a sentence, not the address in it.
final _tail = RegExp(r'''[.,;:!?'\]]+$''');

List<MdRun> _runs(String text, {bool bold = false, bool italic = false}) {
  final runs = <MdRun>[];
  final plain = StringBuffer();
  void add(String words, {bool code = false, String? url}) {
    if (plain.isNotEmpty) {
      runs.add(MdRun('$plain', bold: bold, italic: italic));
      plain.clear();
    }
    if (words.isEmpty) return;
    runs.add(MdRun(words, bold: bold, italic: italic, code: code, url: url));
  }

  var at = 0;
  for (final m in _mark.allMatches(text)) {
    plain.write(text.substring(at, m.start));
    at = m.end;
    if (m.namedGroup('plain') case final mark?) {
      plain.write(mark);
    } else if (m.namedGroup('code') case final code?) {
      add(_code(code), code: true);
    } else if (m.namedGroup('bold') case final inner?) {
      add('');
      runs.addAll(_runs(inner, bold: true, italic: italic));
    } else if (m.namedGroup('italic') case final inner?) {
      add('');
      runs.addAll(_runs(inner, bold: bold, italic: true));
    } else if (m.namedGroup('target') case final target?) {
      final label = _runs(m.namedGroup('label')!);
      final words = label.map((run) => run.text).join();
      final code = label.every((run) => run.code);
      final web = _web.hasMatch(target);
      add(words, code: code, url: web ? target : null);
      // A file on the PC opens nowhere, so its path stays in sight.
      if (!web && words != target) plain.write(' ($target)');
    } else if (m.namedGroup('auto') case final url?) {
      add(url, url: url);
    } else if (m.namedGroup('bare') case final found?) {
      final url = found.replaceFirst(_tail, '');
      add(url, url: url);
      plain.write(found.substring(url.length));
    }
  }
  plain.write(text.substring(at));
  add('');
  return runs;
}

/// Two backticks around code that holds one take a space on each side.
String _code(String text) {
  final code = text.replaceAll('\n', ' ');
  return code.length > 2 && code.startsWith(' ') && code.endsWith(' ')
      ? code.substring(1, code.length - 1)
      : code;
}
