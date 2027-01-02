/// The words of a shell command. Python: `shlex`.
library;

const String _space = ' \t\r\n';
const String _signs = '();<>|&';
final RegExp _safe = RegExp(r'^[a-zA-Z0-9_@%+=:,./-]+$');

/// [text] as one word of a shell command.
String shellQuote(String text) {
  if (text.isEmpty) return "''";
  return _safe.hasMatch(text) ? text : "'${text.replaceAll("'", "'\"'\"'")}'";
}

/// The words of [command].
///
/// With [signs] a run of `();<>|&` is a word of its own, and `#` starts a
/// comment. Throws a [FormatException] when a quote or an escape has no end.
List<String> shellWords(String command, {bool signs = false}) {
  final words = <String>[];
  final word = StringBuffer();
  var isWord = false;
  void end() {
    if (isWord) words.add('$word');
    word.clear();
    isWord = false;
  }

  for (var at = 0; at < command.length; at++) {
    final sign = command[at];
    if (_space.contains(sign)) {
      end();
    } else if (signs && sign == '#') {
      end();
      final next = command.indexOf('\n', at);
      at = next < 0 ? command.length : next;
    } else if (signs && _signs.contains(sign)) {
      end();
      final start = at;
      while (at + 1 < command.length && _signs.contains(command[at + 1])) {
        at++;
      }
      words.add(command.substring(start, at + 1));
    } else if (sign == r'\') {
      if (++at == command.length) throw const FormatException('No escape');
      word.write(command[at]);
      isWord = true;
    } else if (sign == "'" || sign == '"') {
      at = _quoted(command, at, word);
      isWord = true;
    } else {
      word.write(sign);
      isWord = true;
    }
  }
  end();
  return words;
}

/// Adds the text in the quotes that start at [start]; gives their end.
int _quoted(String command, int start, StringBuffer word) {
  final quote = command[start];
  for (var at = start + 1; at < command.length; at++) {
    final sign = command[at];
    if (sign == quote) return at;
    if (sign == r'\' && quote == '"') {
      if (++at == command.length) break;
      if (!r'"\'.contains(command[at])) word.write(r'\');
      word.write(command[at]);
    } else {
      word.write(sign);
    }
  }
  throw const FormatException('No closing quotation');
}
