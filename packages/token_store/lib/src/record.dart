/// Reads the parts of one record of a transcript as Python does.
library;

import 'dart:io';

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/prices.dart';

/// A JSON object.
typedef Json = Map<String, Object?>;

/// Tokens that one screenshot takes, the middle of 484 real ones. Its size in
/// base64 says nothing: the API bills an image by its area.
const int kImageTokens = 2566;

/// Characters that make about one token.
const int kCharsPerToken = 4;

/// What ends in one of these is read as an image.
const Set<String> kImageSuffixes = {
  '.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', //
};

/// A block `<tag>...</tag>` that the harness put in a prompt.
final RegExp wrapper = pythonRegExp(r'<([\w-]+)[^>]*>.*?</\1>', dotAll: true);

final RegExp _spaces = RegExp('[$pythonSpaceClass]+');
final RegExp _commit = pythonRegExp(
  r'\bgit(\s+-C\s+\S+)?\s+commit\b|finish_auto\.sh',
);
final RegExp _command = pythonRegExp(
  r'<command-name>\s*(\S+?)\s*</command-name>',
);
final RegExp _tag = pythonRegExp(
  r'^\W*(DONE|RUNNING|QUESTION|NEEDS ACTION)\W*:',
  multiLine: true,
);
final RegExp _commitLine = RegExp(
  r'^\[[^\]\s]+(?: \(root-commit\))? ([0-9a-f]{7,40})\]',
  multiLine: true,
);
final RegExp _repo = pythonRegExp(
  r'''(?:git\s+-C|\bcd)\s+("[^"]+"|'[^']+'|[^\s;&|]+)''',
);

/// One line as an object; null when it is none.
Json? loadLine(String line) {
  try {
    final value = pythonJsonDecode(line);
    return value is Json ? value : null;
  } on FormatException {
    return null;
  }
}

/// [value] as an object; null when it is none.
Json? objectOf(Object? value) => value is Json ? value : null;

/// `str(value or "")`.
String textOr(Object? value, [String other = '']) =>
    pythonTruthOf(value) ? pythonStrOf(value) : other;

/// `len(text)`: an emoji is one character.
int lengthOf(String text) {
  var pairs = 0;
  for (var at = 0; at < text.length; at++) {
    if ((text.codeUnitAt(at) & 0xfc00) == 0xdc00) pairs++;
  }
  return text.length - pairs;
}

/// `text[:count]`.
String firstOf(String text, int count) =>
    text.length <= count ? text : String.fromCharCodes(text.runes.take(count));

/// The part of [word] after its last slash.
String baseName(String word) => word.substring(word.lastIndexOf('/') + 1);

/// `text.split()`.
List<String> wordsOf(String text) {
  final inner = pythonStrip(text);
  return inner.isEmpty ? const [] : inner.split(_spaces);
}

/// The time of [record] in seconds; null when it has none.
double? stampOf(Json record) {
  final raw = record['timestamp'];
  if (raw is! String) return null;
  final instant = pythonInstantOf(raw);
  return instant == null ? null : instant.microsecondsSinceEpoch / 1000000;
}

/// The blocks of the message in [record].
///
/// Claude Code also saves each message that it sends; the blocks of these
/// records repeat those of the others.
List<Json> blocksOf(Json record) {
  if (record['type'] == 'api-request-blob') return const [];
  final content = objectOf(record['message'])?['content'];
  if (content is! List<Object?>) return const [];
  return content.whereType<Json>().toList();
}

/// The text blocks of [content], one under the other.
String textOf(Object? content) => switch (content) {
  String() => content,
  List<Object?>() => [
    for (final block in content.whereType<Json>())
      if (block['type'] == 'text') textOr(block['text']),
  ].join('\n'),
  _ => '',
};

/// What somebody typed; null for a tool result, a summary, an interrupt and
/// what the harness put in. A slash command keeps its name.
String? promptText(Json record) {
  if (record['type'] != 'user') return null;
  for (final key in const [
    'isMeta', 'isCompactSummary', 'isVisibleInTranscriptOnly', //
  ]) {
    if (pythonTruthOf(record[key])) return null;
  }
  final content = objectOf(record['message'])?['content'];
  if (content is List<Object?> &&
      content.whereType<Json>().any((b) => b['type'] == 'tool_result')) {
    return null;
  }
  final raw = textOf(content);
  var text = pythonStrip(raw.replaceAll(wrapper, ''));
  if (text.isEmpty) text = _command.firstMatch(raw)?[1] ?? '';
  if (text.isEmpty ||
      text.startsWith('[Request interrupted') ||
      text.startsWith('Caveat:')) {
    return null;
  }
  return firstOf(wordsOf(text).join(' '), 120);
}

/// The last status tag in a reply, as `DONE`.
String? finalTag(String text) => _tag.allMatches(text).lastOrNull?[1];

/// The hashes that `git commit` printed.
List<String> commitShas(String text) => [
  for (final match in _commitLine.allMatches(text)) match[1]!,
];

/// Whether [command] makes a commit.
bool isCommit(Object? command) =>
    command is String && _commit.hasMatch(command);

/// The folder in which a commit command ran: what `-C` or `cd` names, else
/// [cwd].
String repoHint(String command, String? cwd) {
  final found = _repo.firstMatch(command)?[1];
  var path = found == null
      ? cwd ?? ''
      : found.replaceAll(RegExp(r'''^["']+|["']+$'''), '');
  if (path.isEmpty) return '';
  final home = Platform.environment['HOME'] ?? '';
  if (path == '~' || path.startsWith('~/')) path = home + path.substring(1);
  if (cwd != null && cwd.isNotEmpty && !path.startsWith('/')) {
    path = '$cwd/$path';
  }
  return _normal(path);
}

/// `os.path.normpath`, for a path that went through `Path` before.
String _normal(String path) {
  final isRooted = path.startsWith('/');
  final root = !isRooted
      ? ''
      : path.startsWith('//') && !path.startsWith('///')
      ? '//'
      : '/';
  final parts = <String>[];
  for (final part in path.split('/')) {
    if (part.isEmpty || part == '.') continue;
    if (part != '..' ||
        (!isRooted && parts.isEmpty) ||
        (parts.isNotEmpty && parts.last == '..')) {
      parts.add(part);
    } else if (parts.isNotEmpty) {
      parts.removeLast();
    }
  }
  final out = root + parts.join('/');
  return out.isEmpty ? '.' : out;
}

/// The table under the heading of the levers; null when there is none.
String? leverTable(String text) {
  final at = text.indexOf('Candidate levers (rule-based)');
  if (at < 0) return null;
  final rows = pythonSplitLines(text.substring(at))
      .skip(1)
      .skipWhile((line) => !line.startsWith('|'))
      .takeWhile((line) => line.startsWith('|'))
      .toList();
  return rows.isEmpty ? null : rows.join('\n');
}

/// Whether the name of [path] is that of an image.
bool isImagePath(String path) {
  final dot = path.lastIndexOf('.');
  return dot != -1 &&
      kImageSuffixes.contains(path.substring(dot).toLowerCase());
}

/// What the result in [block] takes in the context.
int resultTokens(Json block, Object? path) {
  final content = block['content'];
  if (content == null) return 0;
  if (path is String && isImagePath(path)) return kImageTokens;
  return pythonJsonEncode(content).length ~/ kCharsPerToken;
}

/// One answer of the API, with the tokens that it reported.
class Turn {
  /// Creates it.
  new({
    required this.usage,
    required this.context,
    required this.model,
    required this.messageId,
    required this.toolCalls,
    required this.ts,
    this.isSidechain = false,
  });

  /// The answer that [record] is a part of; null when it has no usage.
  static Turn? of(Json record) {
    final message = objectOf(record['message']);
    final raw = objectOf(message?['usage']);
    if (message == null || raw == null) return null;
    final usage = <String, int>{
      for (final MapEntry(:key, :value) in raw.entries) key: ?_whole(value),
    };
    if (raw['cache_creation'] case final Json split) {
      final oneHour = _whole(split['ephemeral_1h_input_tokens']);
      final fiveMinutes = _whole(split['ephemeral_5m_input_tokens']);
      if (oneHour != null) usage[kCache1h] = oneHour;
      if (fiveMinutes != null) usage[kCache5m] = fiveMinutes;
    }
    final model = message['model'];
    final id = message['id'];
    final content = message['content'];
    return Turn(
      usage: usage,
      context:
          (usage['cache_read_input_tokens'] ?? 0) +
          (usage['cache_creation_input_tokens'] ?? 0),
      model: model is String ? model : 'unknown',
      messageId: id is String ? id : '',
      toolCalls: content is List<Object?>
          ? content
                .whereType<Json>()
                .where((block) => block['type'] == 'tool_use')
                .length
          : 0,
      ts: stampOf(record) ?? 0,
      isSidechain: pythonTruthOf(record['isSidechain']),
    );
  }

  static int? _whole(Object? value) => switch (value) {
    int() => value,
    bool() => value ? 1 : 0,
    _ => null,
  };

  /// The tokens by kind.
  final Map<String, int> usage;

  /// What the request sent again.
  int context;

  /// The model that answered.
  final String model;

  /// The id of the message; empty when it has none.
  final String messageId;

  /// The tool calls in it.
  int toolCalls;

  /// When.
  final double ts;

  /// A subagent got it.
  final bool isSidechain;

  /// Takes in another record of the same message. Each repeats the usage, so
  /// the largest number counts; the tool calls are spread over them.
  void add(Turn other) {
    for (final MapEntry(:key, :value) in other.usage.entries) {
      final held = usage[key];
      if (held == null || value > held) usage[key] = value;
    }
    if (other.context > context) context = other.context;
    toolCalls += other.toolCalls;
  }
}

/// Makes one [Turn] of the records of a message: Claude Code writes one for
/// each block, and each repeats the whole usage.
class TurnMerger {
  Turn? _held;
  final Set<String> _seen = {};

  /// Whether more records of an answer may follow.
  bool get isHolding => _held != null;

  /// Takes the next record; gives the answer before it when that is complete.
  Turn? push(Turn turn) {
    final id = turn.messageId;
    if (id.isNotEmpty && id == _held?.messageId) {
      _held!.add(turn);
      return null;
    }
    final done = flush();
    if (id.isEmpty || _seen.add(id)) _held = turn;
    return done;
  }

  /// Gives the answer that it holds.
  Turn? flush() {
    final done = _held;
    _held = null;
    return done;
  }
}
