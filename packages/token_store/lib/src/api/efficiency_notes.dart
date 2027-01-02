/// What the finished notes did cost. Python: `tokens_api/efficiency_notes.py`.
library;

import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// The notes in the token report of [home], the dearest first.
List<Json> readNotes(String home) {
  final notes = readObject('$home/.claude/token-report/notes.json')?['notes'];
  if (notes is! List<Object?>) return const [];
  final rows = <Json>[];
  for (final note in notes.whereType<Json>()) {
    final at = (note['done_at'] as num?)?.toDouble() ?? 0;
    final sessions = note['sessions'];
    rows.add({
      for (final key in const ['id', 'title', 'status', 'priority'])
        key: note[key],
      'done': at == 0 ? null : dayOf(at),
      'done_at': note['done_at'],
      'sessions': sessions is List ? sessions.length : 0,
      'usd': note['usd'] ?? 0.0,
      'tokens': note['tokens'] ?? 0,
    });
  }
  return sortedBy(
    rows,
    (a, b) => (b['usd']! as num).compareTo(a['usd']! as num),
  );
}

/// The [notes] that ended from [since] to [until], by week.
List<Json> notesByWeek(List<Json> notes, double since, double until) {
  final weeks = <String, ({int done, int abandoned, double usd})>{};
  for (final note in notes) {
    final status = note['status'];
    if (status != 'done' && status != 'abandoned') continue;
    final at = (note['done_at']! as num).toDouble();
    if (at < since || at > until) continue;
    final name = mondayOf(dayOf(at));
    final week = weeks[name] ?? (done: 0, abandoned: 0, usd: 0.0);
    weeks[name] = (
      done: week.done + (status == 'done' ? 1 : 0),
      abandoned: week.abandoned + (status == 'done' ? 0 : 1),
      usd: week.usd + (note['usd']! as num),
    );
  }
  return [
    for (final name in weeks.keys.toList()..sort())
      {
        'done': weeks[name]!.done,
        'abandoned': weeks[name]!.abandoned,
        'usd': weeks[name]!.usd,
        'week': name,
        'usd_per_note': ratio(weeks[name]!.usd, weeks[name]!.done),
      },
  ];
}
