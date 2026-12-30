/// Done manually shows at the tap, not when the PC answers (kuhy,
/// 2026-12-22: "clicking done ... requires me to hold it and is not
/// instant, it should trigger and process within 100ms"): the board draws
/// a tapped card in Done, as `done_manually`, until a board from the PC
/// says so itself or the tap fails. The same goes for Done on one of his own
/// sessions.
library;

import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/json.dart';

/// [board] with each card and session in [ids] moved to Done as Done leaves
/// it, done just now: first in Done, which stands by last done.
Board doneNow(Board board, Set<String> ids) {
  if (ids.isEmpty || board.raw.isEmpty) return board;
  final tasks = objs(board.raw, 'tasks');
  final sessions = objs(board.raw, 'sessions');
  final moved = {
    for (final t in [...tasks, ...sessions])
      if (ids.contains(str(t, 'id')) && str(t, 'column') != 'done')
        str(t, 'id'): str(t, 'column'),
  };
  if (moved.isEmpty) return board;
  final now = DateTime.now().millisecondsSinceEpoch ~/ 1000;
  final raw = Map<String, dynamic>.of(board.raw)
    ..['tasks'] = [
      for (final t in tasks)
        if (moved.containsKey(str(t, 'id')))
          Map<String, dynamic>.of(t)
            ..['title'] = doneTitle(t)
            ..['column'] = 'done'
            ..['status'] = 'done_manually'
            ..['stage'] = 'done_manually'
            ..['current'] = 'done manually'
            ..['updated'] = now
            ..['needs'] = null
            ..['actions'] = const <Object>[]
        else
          t,
    ]
    ..['sessions'] = [
      for (final s in sessions)
        if (moved.containsKey(str(s, 'id')))
          Map<String, dynamic>.of(s)
            ..['column'] = 'done'
            ..['kind'] = 'done'
            ..['updated'] = now
        else
          s,
    ]
    ..['columns'] = [
      for (final c in objs(board.raw, 'columns'))
        Map<String, dynamic>.of(c)
          ..['count'] =
              (intOr(c, 'count') ?? 0) +
              (str(c, 'id') == 'done' ? moved.length : 0) -
              moved.values.where((col) => col == str(c, 'id')).length,
    ];
  return Board.fromJson(raw);
}

/// What the card [t] is called once it is done, as the PC names it
/// (service/donetitle.py): a card named after its repo takes its first task
/// and the number of the others, "Fix the login +3 more".
String doneTitle(Map<String, dynamic> t) {
  final title = str(t, 'title');
  final repo = (strOr(t, 'repo') ?? '').split('/').last;
  final tasks = [
    for (final p in objs(t, 'parts'))
      if (str(p, 'state') != 'held') str(p, 'title'),
  ];
  if (tasks.isEmpty || title.toLowerCase() != repo.toLowerCase()) return title;
  final first = tasks.first;
  if (tasks.length == 1) return first;
  final cut = first.length <= _cut
      ? first
      : '${first.substring(0, _cut).replaceFirst(RegExp(r'[ ,.;:-]*\s\S*$'), '')}…';
  return '$cut +${tasks.length - 1} more';
}

/// A longer first task is cut when others follow, so their number shows.
const _cut = 70;

/// The ids of [ids] the PC's [board] does not show in Done yet.
Set<String> stillPending(Board board, Set<String> ids) => {
  for (final t in board.tasks)
    if (ids.contains(t.id) && t.column != 'done') t.id,
  for (final s in board.sessions)
    if (ids.contains(s.id) && s.column != 'done') s.id,
};
