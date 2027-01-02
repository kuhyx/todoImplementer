/// What on a board is worth a ping.
library;

import 'package:phone_relay/src/tree_diff.dart';

/// What a ping counts.
const kCounters = ['needs_you', 'finished', 'failed'];

const _failed = {'run_failed', 'checks_failed'};

/// The counters that each card adds to, by the card.
typedef Marks = Map<String, Set<String>>;

/// Of one [card]: he waits for one that asks and for one that is done.
Set<String> marksOf(Json card) {
  final needs = switch (card['needs']) {
    final Json needs => needs,
    _ => const <String, Object?>{},
  };
  // A task has a `status`, one of his own sessions a `kind`.
  final isFinished = card['status'] == 'finished' || card['kind'] == 'finished';
  return {
    if (card['column'] == 'needs_you' && needs['category'] != 'auto')
      if (isFinished) 'finished' else 'needs_you',
    if (_failed.contains(needs['kind'])) 'failed',
  };
}

/// Of each card and session of [board] that has some.
Marks marked(Json board) => {
  for (final name in const ['tasks', 'sessions'])
    if (board[name] case final List<Object?> items)
      for (final item in items)
        if (item case {'id': final String id})
          if (marksOf(item as Json) case final found when found.isNotEmpty)
            '$name/$id': found,
};

/// Whether both have the same marks.
bool isSameMarks(Marks a, Marks b) =>
    a.length == b.length && !adds(a, b) && !adds(b, a);

/// Whether some card has a mark in [now] that it lacks in [old].
bool adds(Marks old, Marks now) => now.entries.any(
  (entry) => !(old[entry.key] ?? const {}).containsAll(entry.value),
);

/// What a ping says of [found]: counts only, all of them text.
Map<String, String> pingOf(Marks found, DateTime now) => {
  'v': '1',
  for (final name in kCounters)
    name: '${found.values.where((marks) => marks.contains(name)).length}',
  'at': '${now.millisecondsSinceEpoch}'.padLeft(13, '0'),
};
