/// Joins the text of a hook to the run that made it, prices what a block
/// forced, and sums equal marks.
library;

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/marks.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';
import 'package:token_store/src/rows.dart';

const Set<String> _stops = {'Stop', 'SubagentStop'};

typedef _Run = ({String detail, String output});

/// The hooks of one file that wait for more.
class Hooks {
  final Map<HookKey, List<_Run>> _runs = {};
  final List<({MarkRow row, Found found})> _texts = [];
  final List<MarkRow> _untilPrompt = [];
  List<MarkRow> _untilTurn = [];

  /// Keeps what [row] still needs.
  void track(MarkRow row, Found found) {
    switch (found.kind) {
      case 'hook_run':
        _runs.putIfAbsent(found.key, () => []).add((
          detail: row.detail,
          output: found.text,
        ));
      case 'hook_context':
        _texts.add((row: row, found: found));
      case 'hook_block':
        (_stops.contains(row.name) ? _untilPrompt : _untilTurn).add(row);
    }
  }

  /// A new prompt ends what a Stop hook forced.
  void promptOpened() => _untilPrompt.clear();

  /// Charges a call of the API to the blocks before it. An answer is complete
  /// one message late, so its time decides.
  void turn(double usd, double ts) {
    for (final row in [..._untilPrompt, ..._untilTurn]) {
      if (ts > row.where.ts) row.retryUsd += usd;
    }
    _untilTurn = [
      for (final row in _untilTurn)
        if (ts <= row.where.ts) row,
    ];
  }

  /// Names the script behind each text.
  void resolve() {
    for (final (:row, :found) in _texts) {
      final snippet = firstOf(found.text, kSnippet);
      if (snippet.isEmpty) continue;
      final quoted = pythonJsonEncode(snippet);
      final escaped = quoted.substring(1, quoted.length - 1);
      for (final (:detail, :output) in _runs[found.key] ?? const <_Run>[]) {
        if (output.contains(snippet) || output.contains(escaped)) {
          row.detail = detail;
          break;
        }
      }
    }
  }
}

/// One mark for all of the same prompt, kind, name, detail and model, oldest
/// first. A mark before the first call gets [firstModel].
List<MarkRow> mergeMarks(List<MarkRow> rows, String firstModel) {
  final merged = <(int, String, String, String, String), MarkRow>{};
  for (final row in rows) {
    final (:prompt, :ts, :model) = row.where;
    final named = model.isEmpty ? firstModel : model;
    row.where = (prompt: prompt, ts: ts, model: named);
    final key = (prompt, row.kind, row.name, row.detail, named);
    final held = merged[key];
    if (held == null) {
      merged[key] = row;
      continue;
    }
    if (ts < held.where.ts) held.where = row.where;
    held
      ..count += row.count
      ..tokens += row.tokens
      ..extra += row.extra
      ..durationMs += row.durationMs
      ..retryUsd += row.retryUsd;
    held.cost
      ..createUsd += row.cost.createUsd
      ..carryUsd += row.cost.carryUsd
      ..carryCalls += row.cost.carryCalls;
  }
  return sortedBy(merged.values, (a, b) => a.where.ts.compareTo(b.where.ts));
}
