// 1374020a-0 (kuhy, 2026-12-29: "the app should fetch those tasks from ...
// all other of my apps"): the open manual work of the board is in his Tasks
// app, and a tap there opens the card.
import 'package:calendar_handoff/calendar_handoff.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/given_tasks.dart';
import 'package:todo_implementer/sync/local_copy.dart';
import 'package:todo_implementer/sync/offline_relay.dart';

import '../support/fakes.dart';

const _manual = 'MANUAL WORK REQUIRED:';

Json _parts(String id, Map<String, String> states, {String? column}) => {
  ...card(id, column: column ?? 'running'),
  'parts': [
    for (final (i, MapEntry(key: title, value: state))
        in states.entries.indexed)
      {'id': '$id-$i', 'title': title, 'state': state},
  ],
};

Board _board(List<Json> cards) => Board.fromJson(boardJson(cards));

void main() {
  test('only the open manual work is given, by its own id', () {
    final work = manualWork(
      _board([
        _parts('a', {
          'Build it': 'todo',
          '$_manual plug the cable in': 'human',
          'Ship it': 'done',
        }),
        _parts('b', {'$_manual was done': 'human'}, column: 'done'),
        card('c', title: '$_manual  buy a disk', column: 'needs_you'),
        card('d', title: '$_manual bought', column: 'done'),
        card('e', title: 'Claude does this'),
      ]),
    );
    expect(
      {for (final e in work.entries) e.key: e.value.title},
      {'a-1': 'plug the cable in', 'c': 'buy a disk'},
    );
    expect(work['c']!.notes, 'kuhyx/demo');
  });

  test('the steps of a task are lines of its notes', () {
    final part = _parts('a', {'$_manual plug it in': 'human'});
    ((part['parts'] as List).single as Json)['your_steps'] =
        '- 15 min: Open the case';
    final work = manualWork(
      _board([
        {
          ...card('c', title: '$_manual buy a disk', column: 'needs_you'),
          'your_steps': '- 10 min: Pick one\n- 5 min: Pay',
        },
        part,
      ]),
    );
    expect(work['c']!.notes, 'kuhyx/demo\n- 10 min: Pick one\n- 5 min: Pay');
    expect(work['a-0']!.notes, 'kuhyx/demo\n- 15 min: Open the case');
  });

  test(
    'a list is given once, an empty one too, and again after a failure',
    () async {
      final given = <List<String>>[];
      var broken = false;
      final link = GivenTasks(
        give: (tasks) async {
          if (broken) throw StateError('no Tasks');
          given.add([...tasks.keys]);
        },
      );
      final open = _board([card('c', title: '$_manual buy')]);
      await link.from(open);
      await link.from(open);
      expect(given, [
        ['c'],
      ]);
      broken = true;
      await link.from(_board([]));
      broken = false;
      await link.from(_board([]));
      expect(given.last, isEmpty, reason: 'done work leaves Tasks');
      expect(given, hasLength(2));
    },
  );

  test(
    'a first empty list is given: Tasks may still have an old one',
    () async {
      final given = <Map<String, HandedTask>>[];
      await GivenTasks(give: (tasks) async => given.add(tasks))
          .from(_board([]));
      expect(given, [isEmpty]);
    },
  );

  test('the relay hands over the live board, not the kept one', () async {
    SharedPreferences.setMockInitialValues({});
    final local = PrefsLocalCopy(await SharedPreferences.getInstance());
    await local.saveSnap('board', (
      rev: 1,
      id: 'a',
      value: boardJson([card('old')]),
    ));
    final inner = FakeRelay();
    final seen = <List<String>>[];
    final sub = OfflineRelay(
      inner,
      local,
      onBoard: (b) => seen.add([for (final t in b.tasks) t.id]),
    ).boards().listen((_) {});
    await pumpEventQueue();
    expect(seen, isEmpty);
    inner.push(boardJson([card('new', updated: 1)]));
    await pumpEventQueue();
    expect(seen, [
      ['new'],
    ]);
    await sub.cancel();
  });
}
