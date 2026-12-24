/// One page of a session's transcript (`sessions.schema.json`
/// `$defs/transcript` and `$defs/transcript_entry`): prompts and replies in
/// full, one row per tool call (its input in full, its output cut at 4,000
/// characters), a sub-agent call as one row. Claude's thinking
/// comes where the session kept its text. The server drops hook and system
/// records; the app only draws what it gets.
library;

import 'package:flutter/foundation.dart';
import 'package:todo_implementer/model/json.dart';

/// What an entry is.
enum EntryKind {
  /// What kuhy typed.
  prompt,

  /// Claude's text.
  reply,

  /// Claude's thinking, where the session kept its text.
  thinking,

  /// One tool call.
  tool,

  /// A tool's output that came after its call was served (an `after`
  /// page): it fills the tool row with the same id.
  result;

  /// Parses [s]; an unknown kind reads as [reply].
  static EntryKind of(String s) =>
      values.firstWhere((v) => v.name == s, orElse: () => reply);
}

/// One transcript entry.
@immutable
class TranscriptEntry {
  /// Creates an entry.
  const new({
    required this.kind,
    this.id,
    this.ts,
    this.text = '',
    this.name,
    this.agent = false,
    this.input,
    this.output,
    this.cut = false,
    this.error = false,
  });

  /// Parses one entry.
  factory fromJson(Json j) => TranscriptEntry(
    kind: EntryKind.of(str(j, 'kind')),
    id: strOr(j, 'id'),
    ts: strOr(j, 'ts'),
    text: str(j, 'text'),
    name: strOr(j, 'name'),
    agent: flag(j, 'agent'),
    input: strOr(j, 'input'),
    output: strOr(j, 'output'),
    cut: flag(j, 'cut'),
    error: flag(j, 'error'),
  );

  /// Its kind.
  final EntryKind kind;

  /// tool and result: the tool_use id.
  final String? id;

  /// When it was written.
  final String? ts;

  /// The prompt or reply in full; a tool's one-line summary.
  final String text;

  /// tool: the tool's name.
  final String? name;

  /// tool: a sub-agent call (input its prompt, output its final result).
  final bool agent;

  /// tool: its input in full (JSON text), or a sub-agent's prompt.
  final String? input;

  /// tool and result: the output, cut at 4,000 characters; null while none.
  final String? output;

  /// The output was cut.
  final bool cut;

  /// The output is an error.
  final bool error;

  /// This tool row with [result]'s output.
  TranscriptEntry filledBy(TranscriptEntry result) => TranscriptEntry(
    kind: kind,
    id: id,
    ts: ts,
    text: text,
    name: name,
    agent: agent,
    input: input,
    output: result.output,
    cut: result.cut,
    error: result.error,
  );
}

/// How far the running turn is.
typedef TurnSteps = ({
  /// Tool calls since the prompt.
  int steps,

  /// The tool that runs right now, null between two.
  String? tool,

  /// When the prompt was written.
  DateTime? since,

  /// Whether the prompt is among the entries; else the turn is longer.
  bool whole,
});

/// The turn at the end of [entries]: nobody knows how many steps it will
/// take, only how many it took.
TurnSteps turnSteps(List<TranscriptEntry> entries) {
  final prompt = entries.lastIndexWhere((e) => e.kind == EntryKind.prompt);
  final turn = entries.sublist(prompt < 0 ? 0 : prompt);
  final last = turn.lastOrNull;
  return (
    steps: turn.where((e) => e.kind == EntryKind.tool).length,
    tool: last?.kind == EntryKind.tool && last?.output == null
        ? last?.name
        : null,
    since: DateTime.tryParse(turn.firstOrNull?.ts ?? ''),
    whole: prompt >= 0,
  );
}

/// One page (`$defs/transcript`).
@immutable
class TranscriptPage {
  /// Creates a page.
  const new({
    this.entries = const [],
    this.start = 0,
    this.end = 0,
    this.more = false,
    this.running = false,
  });

  /// Parses a page; RTDB drops an empty list, so a missing one is empty.
  factory fromJson(Json j) => TranscriptPage(
    entries: objs(j, 'entries').map(TranscriptEntry.fromJson).toList(),
    start: intOr(j, 'start') ?? 0,
    end: intOr(j, 'end') ?? 0,
    more: flag(j, 'more'),
    running: flag(j, 'running'),
  );

  /// Entries, oldest first.
  final List<TranscriptEntry> entries;

  /// Byte offset of the first entry (`before` for the older page).
  final int start;

  /// Byte offset after the last entry (`after` for the poll).
  final int end;

  /// Older entries exist before [start].
  final bool more;

  /// A turn runs in it: keep polling.
  final bool running;
}

/// [older] then [newer], every `result` folded into the tool row with its
/// id (a result whose row is not loaded is dropped).
List<TranscriptEntry> foldEntries(
  List<TranscriptEntry> older,
  List<TranscriptEntry> newer,
) {
  final out = [...older];
  for (final e in newer) {
    if (e.kind != EntryKind.result) {
      out.add(e);
      continue;
    }
    final at = out.lastIndexWhere(
      (t) => t.kind == EntryKind.tool && t.id == e.id,
    );
    if (at >= 0) out[at] = out[at].filledBy(e);
  }
  return out;
}
