/// The rows that one transcript file gives to the store.
library;

import 'package:token_store/src/active.dart';

/// What it cost to put a piece of text in the context, and to read it again
/// with every later call until a compaction dropped it.
class Cost {
  /// Dollars to write it to the cache.
  double createUsd = 0;

  /// Dollars to read it again.
  double carryUsd = 0;

  /// The calls that read it again.
  int carryCalls = 0;
}

/// When something happened: the prompt, the second, the model that served.
typedef Where = ({int prompt, double ts, String model});

/// One call of the API, with its price.
typedef TurnRow = ({
  double ts,
  String model,
  double usd,
  int context,
  int prompt,
  Map<String, int> usage,
});

/// One prompt that somebody typed.
typedef PromptRow = ({int index, double ts, String id, String text});

/// The calls of one tool in one prompt.
class ToolRow {
  /// No call yet.
  new(this.prompt, this.name);

  /// The prompt.
  final int prompt;

  /// The tool.
  final String name;

  /// How many calls.
  int calls = 0;

  /// What the results take in the context.
  int resultTokens = 0;

  /// Its part of the price of the calls of the API.
  double usd = 0;

  /// What its results cost later.
  final Cost cost = Cost();
}

/// A call of the tool `Agent`: here a subagent starts.
typedef AgentCall = ({
  String toolUseId,
  String agentId,
  int prompt,
  double ts,
  String description,
  String subagentType,
  String model,
  double resultTs,
  String status,
});

/// A `git commit` in this file; [CommitRow.sha] is empty when it did not show.
typedef CommitRow = ({
  int prompt,
  double ts,
  double endTs,
  String sha,
  String repo,
});

/// One tool call with its result.
class CallRow {
  /// A call that waits for its result.
  new(
    this.where, {
    required this.name,
    required this.family,
    required this.target,
    required this.signature,
    required this.messageId,
  });

  /// When.
  final Where where;

  /// The tool.
  final String name;

  /// The group of a panel, as `git status` or `Read:memory`.
  final String family;

  /// The one thing that it touched.
  final String target;

  /// Equal for two equal calls.
  final String signature;

  /// The message that asked for it.
  final String messageId;

  /// When the result came; 0 when none came.
  double endTs = 0;

  /// The calls of the same message.
  int batch = 1;

  /// What the result takes in the context.
  int resultTokens = 0;

  /// The images in the result.
  int images = 0;

  /// Why it failed; empty when it did not.
  String errorKind = '';

  /// What the result cost.
  final Cost cost = Cost();
}

/// Something in the context that is no tool call: a hook, an image, a
/// compaction.
class MarkRow {
  /// A mark of this [kind] and [name].
  new(
    this.where,
    this.kind,
    this.name, {
    this.detail = '',
    this.count = 1,
    this.tokens = 0,
    this.extra = 0,
    this.durationMs = 0,
  });

  /// When.
  Where where;

  /// As `hook_run`, `attach`, `compaction`.
  final String kind;

  /// The hook, or the kind of attachment.
  final String name;

  /// The script of the hook, or a path.
  String detail;

  /// How often.
  int count;

  /// What it takes in the context.
  int tokens;

  /// The tokens after a compaction.
  int extra;

  /// How long it ran.
  int durationMs;

  /// The price of the calls that a block forced.
  double retryUsd = 0;

  /// What it cost to keep.
  final Cost cost = Cost();
}

/// What the table `turns` does not hold of one call of the API.
typedef TurnDetail = ({
  Where where,
  double latency,
  int written1h,
  int written5m,
  int text,
  int tool,
  int thinking,
  int toolCalls,
});

/// All that one transcript file gives to the store.
class FileFacts {
  /// Nothing read yet.
  new(this.key, this.sessionId, {this.parent, this.meta = const {}});

  /// The id of the session, with the agent behind it for a subagent.
  final String key;

  /// The id of the main session.
  final String sessionId;

  /// The main session of a subagent; null for a main session.
  final String? parent;

  /// What Claude Code wrote about a subagent.
  final Map<String, Object?> meta;

  /// The folder where it ran.
  String? cwd;

  /// How the last reply ended, as `DONE`.
  String? finalTag;

  /// The first and the last second.
  Span span = (0, 0);

  /// The calls of the API.
  final List<TurnRow> turns = [];

  /// The prompts.
  final List<PromptRow> prompts = [];

  /// The tools of each prompt.
  List<ToolRow> tools = [];

  /// The subagents that it started.
  final List<AgentCall> agentCalls = [];

  /// The runs of work.
  List<Span> activity = [];

  /// The tables of a token audit that it printed.
  final List<(double, String)> leverTables = [];

  /// The commits.
  final List<CommitRow> commits = [];

  /// The messages to agents.
  final List<(double, String)> messages = [];

  /// The tool calls.
  List<CallRow> calls = [];

  /// The marks.
  List<MarkRow> marks = [];

  /// The rest about each call of the API.
  List<TurnDetail> turnDetails = [];
}
