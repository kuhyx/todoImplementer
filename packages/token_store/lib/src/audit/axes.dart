/// The sessions rolled up along the axes that the report ranks.
/// Python: `tokens/audit/attribute.py`.
///
/// Only [Totals] goes into the check that nothing was lost; all else is for an
/// order.
library;

import 'package:token_store/src/audit/model.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// A session with more answers is long. Such ones were about 90% of all spend:
/// each call pays for the context that came together before it.
const int kLongSession = 400;

/// A result with more tokens is big: a range or `head` would have cut it.
const int kBigResult = 2000;

/// The raw tokens as the API reported them.
class Totals {
  /// The tokens by kind.
  final Map<String, int> byKind = {};

  /// The weighted tokens.
  double weightedTokens = 0;

  /// The answers.
  int turns = 0;

  void _add(AuditSession session) {
    for (final turn in session.turns) {
      for (final kind in kWeights.keys) {
        byKind.count(kind, turn.usage[kind] ?? 0);
      }
      weightedTokens += weighted(turn.usage);
      turns++;
    }
  }
}

/// How much, and over how many.
class Tally {
  /// The sum.
  double total = 0;

  /// The number of things in it.
  int count = 0;

  /// Takes one more in.
  void add(num amount) {
    total += amount;
    count++;
  }
}

/// How often calls that do not need each other shared one message. One that
/// stands alone sends the whole conversation again for a single result.
class Batching {
  /// The messages with a call.
  int messages = 0;

  /// The ones with more than one.
  int batched = 0;

  /// All calls.
  int calls = 0;

  /// The part of the messages that had more than one call.
  double get share => messages == 0 ? 0 : batched / messages;

  /// The calls of a message; 1 when nothing was ever put together.
  double get perMessage => messages == 0 ? 0 : calls / messages;

  // By the id of the message: the transcript has a record for each call.
  void _add(List<Turn> turns) {
    final perMessage = <String, int>{};
    for (final turn in turns) {
      if (turn.toolCalls == 0 || turn.messageId.isEmpty) continue;
      perMessage.count(turn.messageId, turn.toolCalls);
    }
    for (final count in perMessage.values) {
      messages++;
      calls += count;
      if (count > 1) batched++;
    }
  }
}

/// Every order that the report needs.
class Axes {
  /// Goes through the [sessions] once.
  new(Iterable<AuditSession> sessions) {
    for (final session in sessions) {
      totals._add(session);
      final cwd = session.cwd ?? '';
      projects.count(cwd.isEmpty ? 'unknown' : cwd, session.cost.truncate());
      for (final turn in session.turns) {
        if (turn.isSidechain) sidechain.add(weighted(turn.usage));
      }
      batching._add(session.turns);
      session.calls.forEach(_addCall);
      if (session.coldStartTokens case final cold when cold != 0) {
        coldStart.add(cold);
      }
      imageCost += session.imageCost;
      if (session.turns.length > kLongSession) longSessions.add(session.cost);
    }
  }

  /// The raw numbers.
  final Totals totals = Totals();

  /// The weighted tokens by working folder.
  final Map<String, int> projects = {};

  /// The tokens of the results by tool.
  final Map<String, int> toolTokens = {};

  /// The calls by tool.
  final Map<String, int> toolCalls = {};

  /// The tokens of the big results by tool.
  final Map<String, int> bigTokens = {};

  /// The calls by MCP server.
  final Map<String, int> servers = {};

  /// The calls by skill.
  final Map<String, int> skills = {};

  /// The answers of subagents.
  final Tally sidechain = Tally();

  /// The prefix that each new session pays for.
  final Tally coldStart = Tally();

  /// The images, as they were read once.
  final Tally images = Tally();

  /// The sessions over [kLongSession].
  final Tally longSessions = Tally();

  /// The weighted tokens of sending images again: what can be compared with
  /// the cost of a session, as [images] cannot.
  double imageCost = 0;

  /// The calls by message.
  final Batching batching = Batching();

  void _addCall(AuditCall call) {
    toolTokens.count(call.name, call.resultTokens);
    toolCalls.count(call.name);
    if (call.resultTokens > kBigResult) {
      bigTokens.count(call.name, call.resultTokens);
    }
    if (call.mcpServer case final server?) servers.count(server);
    if (call.skill case final skill?) skills.count(skill);
    if (call.isImage) images.add(call.resultTokens);
  }
}

/// How far the sum of the [sessions] is from the raw [totals], as a part of
/// them: a session that was lost or counted twice shows here.
double driftOf(Totals totals, Iterable<AuditSession> sessions) {
  final whole = totals.weightedTokens;
  if (whole == 0) return 0;
  return (pythonSum(sessions.map((session) => session.cost)) - whole).abs() /
      whole;
}
