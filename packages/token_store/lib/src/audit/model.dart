/// What the audit keeps of each transcript, and what a token weighs.
/// Python: `tokens/audit/model.py`.
library;

import 'dart:math';

import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// The price of each kind of token next to plain input, in the order of a
/// report.
///
/// Most tokens are cache reads and cost little: an order by plain numbers
/// names the wrong culprits.
const Map<String, double> kWeights = {
  'input_tokens': 1,
  'cache_creation_input_tokens': 1.25,
  'cache_read_input_tokens': 0.1,
  'output_tokens': 5,
};

/// A context below this part of the one before comes after a compaction: the
/// images from before it are sent no more.
const double kCompactionDrop = 0.7;

/// The tokens of [usage], each by its weight.
double weighted(Map<String, int> usage) => pythonSum([
  for (final MapEntry(:key, :value) in kWeights.entries)
    value * (usage[key] ?? 0),
]);

/// One answer of the model, as the API counted it.
///
/// The transcript can have several records of one message, one for each tool
/// call; [messageId] is the same in all of them.
typedef Turn = ({
  Map<String, int> usage,
  // What the request sent again: cache reads and cache writes.
  int context,
  String model,
  bool isSidechain,
  String messageId,
  int toolCalls,
  double timestamp,
});

/// One call of a tool; the size of its result is an estimate.
class AuditCall {
  /// Call of the tool [name].
  const new(
    this.name,
    this.resultTokens, {
    this.path,
    this.skill,
    this.isCommit = false,
  });

  /// The tool.
  final String name;

  /// About the tokens of the result.
  final int resultTokens;

  /// The file that it read or wrote.
  final String? path;

  /// The skill that it started.
  final String? skill;

  /// A commit: the best sign that something got done.
  final bool isCommit;

  /// The result is a picture.
  bool get isImage {
    final dot = path?.lastIndexOf('.') ?? -1;
    return dot >= 0 &&
        kImageSuffixes.contains(path!.substring(dot).toLowerCase());
  }

  /// The MCP server of the tool; null for one of Claude Code.
  String? get mcpServer {
    final parts = name.split('__');
    return parts.length >= 3 && parts.first == 'mcp' ? parts[1] : null;
  }
}

/// What one transcript adds to the audit.
class AuditSession {
  /// The session [id] of the transcript at [path].
  new(
    this.id,
    this.path, {
    this.cwd,
    this.turns = const [],
    this.calls = const [],
    this.parentId,
    this.agentType,
    this.description,
    this.imageCost = 0,
  });

  /// The session.
  final String id;

  /// The transcript.
  final String path;

  /// The folder that it started in.
  final String? cwd;

  /// The answers, in order.
  final List<Turn> turns;

  /// The calls of tools, in order.
  final List<AuditCall> calls;

  /// For a subagent: the session that started it.
  final String? parentId;

  /// For a subagent: its type.
  final String? agentType;

  /// For a subagent: what it was for.
  final String? description;

  /// The weighted tokens of the images that were sent again.
  final double imageCost;

  /// The weighted tokens of all answers.
  late final double cost = pythonSum(turns.map((turn) => weighted(turn.usage)));

  /// The largest context that one request sent again.
  int get maxContext => turns.fold(0, (most, turn) => max(most, turn.context));

  /// The tokens that went to the cache before there was one to read: what each
  /// new session costs before it does any work.
  int get coldStartTokens => [
    for (final Turn(:usage) in turns)
      if ((usage['cache_read_input_tokens'] ?? 0) == 0)
        usage['cache_creation_input_tokens'] ?? 0,
  ].fold(0, (sum, tokens) => sum + tokens);
}
