// 21b9c44a-0 (kuhy, 2026-12-29): two tasks he sent joined the repo's one card
// and nothing said so; "when I tried to find them I failed". After a send the
// board says where the task went and opens that card.
import 'package:design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/board_view.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/model/sent_tasks.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/board/card_sheet.dart';
import 'package:todo_implementer/ui/board/new_task_door.dart';

import '../support/detail_harness.dart';
import '../support/fakes.dart';

Finder _key(String k) => find.byKey(Key(k));

Json _part(String id, String title, String state) => {
  'id': id,
  'title': title,
  'state': state,
  'edit': {'enabled': true, 'reason': null},
};

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  Future<FakeRelay> send(WidgetTester tester, Json answer) async {
    pixel6a(tester);
    final relay = FakeRelay();
    relay.outcomes['new_task'] = RelayOk(answer);
    await tester.pumpWidget(
      MaterialApp(
        theme: buildDarkTheme(),
        home: Scaffold(
          body: SafeArea(child: BoardPage(relay: relay)),
        ),
      ),
    );
    relay.push(boardJson([card('a1', repo: 'kuhyx/demo', title: 'demo')]));
    await settle(tester);
    await tester.tap(_key('new-task'));
    await settle(tester);
    await tester.tap(_key('nt-repo-kuhyx/demo'));
    await tester.enterText(_key('nt-body'), 'Videos on mobile data');
    await settle(tester);
    await tester.tap(_key('nt-send'));
    await settle(tester);
    return relay;
  }

  final task = card('a1', repo: 'kuhyx/demo', title: 'demo');

  testWidgets('a task that joined a card says which one, and Open shows it', (
    tester,
  ) async {
    await send(tester, {'note': 'n', 'started': true, 'task': task});
    expect(find.text("Sent to Claude, on demo's card."), findsOneWidget);
    await tester.tap(find.text('Open'));
    await settle(tester);
    final sheet = tester.widget<CardSheet>(find.byType(CardSheet));
    expect(sheet.card.id, 'a1');
  });

  testWidgets('one Claude has not got yet says so; the word goes by itself', (
    tester,
  ) async {
    await send(tester, {'note': 'n', 'started': false, 'task': task});
    expect(
      find.text("On demo's card. Claude gets it as soon as it can."),
      findsOneWidget,
    );
    await tester.pump(const Duration(seconds: 10));
    await settle(tester);
    expect(find.byType(SnackBar), findsNothing);
  });

  testWidgets('a task written offline says that it waits on the phone', (
    tester,
  ) async {
    await send(tester, {'queued': true});
    expect(find.textContaining('Kept on the phone'), findsOneWidget);
    expect(find.text('Open'), findsNothing);
  });

  test('the words for several repos, no repo and his own work', () {
    final other = {...task, 'id': 'b1'};
    expect(
      SentTasks([
        {'started': true, 'task': task},
        {'started': true, 'task': other},
      ]).words,
      'Sent to Claude, on 2 cards.',
    );
    expect(
      SentTasks(
        [
          {'started': true, 'task': task},
        ],
        picked: const ['kuhyx/demo', 'kuhyx/focus-guard'],
      ).words,
      "Sent to Claude, on demo's card. "
      'Skipped focus-guard: no longer on GitHub.',
    );
    expect(
      SentTasks(const [
        {'note': 'n', 'started': false},
      ]).words,
      'Sent. Claude finds the repo for it.',
    );
    expect(
      SentTasks([
        {'started': false, 'task': task},
      ], manual: true).words,
      "On demo's card, for you to do.",
    );
  });

  test('one task over several repos says so and is found under each', () {
    final many = {
      ...task,
      'title': 'Blue icons',
      'repo': null,
      'repos': ['kuhyx/demo', 'kuhyx/other'],
    };
    expect(
      SentTasks(
        [
          {'started': true, 'task': many},
        ],
        picked: const ['kuhyx/demo', 'kuhyx/other', 'kuhyx/dead'],
      ).words,
      'Sent to Claude: one task over 2 repos. '
      'Skipped dead: no longer on GitHub.',
    );
    final card = TaskCard.fromJson(many);
    expect(cardLine(card), 'demo, other');
    expect(searchTexts((card: card, session: null)), contains('kuhyx/other'));
    expect(searchTexts((card: card, session: null)), isNot(contains('yours')));
  });

  test('the search finds a card by a task on it, and its line counts them', () {
    final board = Board.fromJson(
      boardJson([
        {
          ...task,
          'parts': [
            _part('n-0', 'Stop negative times', 'done'),
            _part('n-1', 'Night colours', 'todo'),
            _part('n-2', 'Videos on mobile data', 'todo'),
          ],
        },
        card('o1', repo: 'kuhyx/other'),
      ]),
    );
    final found = [
      for (final v in buildView(board, const ViewState(query: 'mobile data')))
        ...v.tiles,
    ];
    expect(found.map((t) => t.card?.id), ['a1']);
    expect(cardLine(board.tasks.first), '2 tasks: Night colours');
  });
}
