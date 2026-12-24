import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/model/merges.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/board/new_task_sheet.dart';

import '../support/fakes.dart';

Future<void> _settle(WidgetTester tester) async {
  for (var i = 0; i < 4; i++) {
    await tester.pump(const Duration(milliseconds: 250));
  }
}

Future<FakeRelay> _pump(WidgetTester tester) async {
  pixel6a(tester);
  final relay = FakeRelay();
  await tester.pumpWidget(
    MaterialApp(
      theme: buildDarkTheme(),
      home: Scaffold(
        body: SafeArea(child: BoardPage(relay: relay)),
      ),
    ),
  );
  relay.push(
    boardJson([
      card('a1', repo: 'kuhyx/demo'),
      card('y1', repo: null),
      card('o1', repo: 'kuhyx/other'),
    ]),
  );
  await _settle(tester);
  return relay;
}

List<String> _kinds(FakeRelay r) => [for (final (k, _) in r.sent) k];

void main() {
  test('newTaskValid wants a first line', () {
    expect(newTaskValid('Fix it'), isTrue);
    expect(newTaskValid('  '), isFalse);
  });

  testWidgets('[4789e9db-0] each sort changes the first page of Done', (
    tester,
  ) async {
    final relay = await _pump(tester);
    // More sessions than a page holds, and one card per repo: sessions used
    // to come first in every sort, and repo heads hid the order after them.
    relay.push(
      boardJson(
        [
          for (var i = 0; i < 30; i++)
            card(
              'c$i',
              column: 'done',
              status: 'done',
              repo: 'kuhyx/r${i.toString().padLeft(2, '0')}',
              priority: i == 11 ? 'high' : 'low',
              cost: i == 22 ? 9 : 1,
              updated: 100 + i,
              title: i == 17 ? 'aaa' : 'card $i',
            ),
        ],
        extra: {
          'sessions': [
            for (var i = 0; i < 20; i++)
              {
                'id': 'session-$i',
                'column': 'done',
                'kind': 'done',
                'title': 'zz $i',
                'updated': 200 - i,
              },
          ],
        },
      ),
    );
    await _settle(tester);
    await tester.tap(find.byKey(const ValueKey('col-done')));
    await _settle(tester);
    Future<void> pick(IconData icon) async {
      await tester.tap(find.byKey(const Key('sort')));
      await _settle(tester);
      await tester.tap(find.byIcon(icon).last);
      await _settle(tester);
    }

    // the tile drawn at the top left of the shown page
    void first(String key) {
      final at = tester.getTopLeft(find.byKey(ValueKey(key)));
      final page = tester.getTopLeft(find.byType(PageView));
      expect(at.dx - page.dx, inInclusiveRange(0, 40), reason: key);
      expect(at.dy - page.dy, inInclusiveRange(0, 40), reason: key);
    }

    await pick(Icons.schedule);
    first('session-card-session-0');
    // a new order starts on its first page
    await tester.fling(find.byType(PageView), const Offset(-300, 0), 1000);
    await _settle(tester);
    expect(find.byKey(const ValueKey('session-card-session-0')), findsNothing);
    await pick(Icons.attach_money);
    first('card-c22');
    await pick(Icons.sort_by_alpha);
    first('card-c17');
    await pick(Icons.flag_outlined);
    first('card-c11');
  });

  testWidgets('a tile counts its open notes, not its parts', (tester) async {
    final relay = await _pump(tester);
    Json parts(String id, List<(String, String)> of) => card(id)
      ..['parts'] = [
        for (final (part, state) in of)
          {'id': part, 'title': part, 'state': state},
      ];
    relay.push(
      boardJson([
        parts('two', [
          ('aaaa1111-0', 'working'),
          ('aaaa1111-1', 'todo'),
          ('bbbb2222-0', 'built'),
        ]),
        parts('one', [('cccc3333-0', 'working'), ('cccc3333-1', 'todo')]),
        parts('rest', [
          ('dddd4444-0', 'todo'),
          ('eeee5555-0', 'held'), // on its older run's own card
          ('ffff6666-0', 'done'), // closed in the todo app
        ]),
      ]),
    );
    await _settle(tester);
    expect(tester.widget<Text>(find.byKey(const Key('card-notes'))).data, '2');
    expect(find.bySemanticsLabel(RegExp('2 notes')), findsOneWidget);
  });

  testWidgets('merge strip: dismiss taps, merge long-presses, refusals', (
    tester,
  ) async {
    final relay = await _pump(tester);
    expect(find.byKey(const Key('merge-strip')), findsNothing);
    relay.mergesOut.add(
      mergesOf({
        'suggestions': [mergeJson('abcdefabcdef')],
      }),
    );
    await _settle(tester);
    expect(find.byKey(const Key('merge-strip')), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('action-dismiss')));
    await _settle(tester);
    relay.outcomes['merge_merge'] = const RelayFailed(
      code: 'disabled',
      error: 'no',
    );
    await tester.longPress(find.byKey(const ValueKey('action-merge')));
    await _settle(tester);
    expect(_kinds(relay), ['merge_dismiss', 'merge_merge']);
    expect(relay.sent.first.$2['group'], 'abcdefabcdef');
    expect(find.byKey(const Key('board-failure')), findsOneWidget);
  });

  testWidgets('new task: filtered repo prefilled, sends, refusal shows', (
    tester,
  ) async {
    final relay = await _pump(tester);
    await tester.tap(find.byKey(const Key('repo')));
    await _settle(tester);
    await tester.tap(find.text('other').last);
    await _settle(tester);
    await tester.tap(find.byKey(const Key('new-task')));
    await _settle(tester);
    final send = find.byKey(const Key('nt-send'));
    expect(tester.widget<IconButton>(send).onPressed, isNull);
    await tester.enterText(find.byKey(const Key('nt-body')), 'Do it\nmore');
    await _settle(tester);
    relay.outcomes['new_task'] = const RelayFailed(code: 'offline', error: 'x');
    await tester.tap(send);
    await _settle(tester);
    expect(find.byKey(const Key('nt-failure')), findsOneWidget);
    expect(relay.sent.last.$2, {
      'args': {'repo': 'kuhyx/other', 'title': 'Do it', 'body': 'more'},
    });
    relay.outcomes.remove('new_task');
    await tester.tap(find.byKey(const Key('nt-repos-folded')));
    await _settle(tester);
    await tester.tap(find.byKey(const Key('nt-repo-kuhyx/demo')));
    await tester.tap(find.byKey(const Key('nt-repo-kuhyx/other')));
    await tester.tap(find.byKey(const Key('nt-repos-done')));
    await tester.enterText(find.byKey(const Key('nt-body')), 'Do it');
    await _settle(tester);
    await tester.tap(send);
    await _settle(tester);
    expect(relay.sent.last.$2, {
      'args': {'repo': 'kuhyx/demo', 'title': 'Do it'},
    });
    expect(find.byKey(const Key('nt-send')), findsNothing);
  });
}
