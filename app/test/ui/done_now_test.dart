// kuhy, 2026-12-22: "clicking done (the double checkmark) requires me to hold
// it and is not instant, it should trigger and process within 100ms". One
// tap closes the sheet and the card sits in Done before the PC answers; a
// refusal puts it back.
import 'dart:async';
import 'dart:convert';

import 'package:design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/done_now.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/http_relay.dart';
import 'package:todo_implementer/ui/board/board_page.dart';

import '../support/fakes.dart';

final _board = boardJson([
  card('b1', actions: [action('done-manually')]),
  card('b2'),
]);

Future<FakeRelay> _open(WidgetTester tester) async {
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
  relay.push(_board);
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const ValueKey('card-b1')));
  await tester.pumpAndSettle();
  return relay;
}

void main() {
  test('doneNow moves the card to Done and counts it there', () {
    final board = doneNow(Board.fromJson(_board), {'b1'});
    final b1 = board.tasks.firstWhere((t) => t.id == 'b1');
    expect(
      (b1.column, b1.status, b1.actions.isEmpty),
      ('done', 'done_manually', true),
    );
    // done just now, so it is the first in Done
    final now = DateTime.now().millisecondsSinceEpoch ~/ 1000;
    expect(b1.updated, closeTo(now, 60));
    final counts = {for (final c in board.columns) c.id: c.count};
    expect((counts['backlog'], counts['done']), (1, 1));
    expect(stillPending(board, {'b1'}), isEmpty);
  });

  test('a card named after its repo is named after its tasks at the tap', () {
    Map<String, dynamic> card(String title, List<String> tasks) => {
      'title': title,
      'repo': 'kuhyx/demo',
      'parts': [
        {'title': 'runs elsewhere', 'state': 'held'},
        for (final t in tasks) {'title': t, 'state': 'todo'},
      ],
    };
    expect(doneTitle(card('demo', ['Fix it'])), 'Fix it');
    expect(doneTitle(card('demo', ['Fix it', 'b', 'c'])), 'Fix it +2 more');
    expect(doneTitle(card('Pay', ['Fix it'])), 'Pay');
    expect(doneTitle(card('demo', [])), 'demo');
    // in full, as the PC says it: the tile shows the card's `short`
    final long = 'Fix the login ' * 9;
    expect(doneTitle(card('demo', [long, 'b'])), '$long +1 more');
  });

  testWidgets('one tap: the sheet closes and the card is in Done', (
    tester,
  ) async {
    final relay = await _open(tester);
    await tester.tap(find.byKey(const ValueKey('action-done-manually')));
    await tester.pump(const Duration(milliseconds: 100));
    expect(relay.acts.single.$1, 'task_done_manually');
    await tester.pumpAndSettle();
    expect(find.byType(BottomSheet), findsNothing);
    expect(find.byKey(const ValueKey('card-b1')), findsNothing);
    await tester.tap(find.byKey(const ValueKey('col-done')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('card-b1')), findsOneWidget);
  });

  testWidgets('a refused tap puts the card back with the failure glyph', (
    tester,
  ) async {
    final relay = await _open(tester);
    relay.scripts['task_done_manually'] = [
      RelayFailed(code: 'disabled', error: 'shipping', retry: false),
    ];
    await tester.tap(find.byKey(const ValueKey('action-done-manually')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('card-b1')), findsOneWidget);
    expect(find.byKey(const Key('board-failure')), findsOneWidget);
  });

  // 1d81e680-0
  group('Done on the tile of a session that says it is done', () {
    const id = 'aaaaaaaa-0000-4000-8000-000000000001';
    final tile = find.byKey(const ValueKey('session-card-$id'));
    final button = find.byKey(const ValueKey('session-done-$id'));

    Future<FakeRelay> show(WidgetTester tester) async {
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
        boardJson(
          [card('b2')],
          extra: {
            'sessions': [
              {
                'id': id,
                'column': 'needs_you',
                'kind': 'finished',
                'title': 'alpha',
                'updated': 1,
              },
            ],
          },
        ),
      );
      await tester.pumpAndSettle();
      return relay;
    }

    testWidgets('one tap marks it, and it is in Done at once', (tester) async {
      final relay = await show(tester);
      relay.gate = Completer<void>(); // the PC has not answered
      await tester.tap(button);
      await tester.pump(const Duration(milliseconds: 100));
      expect(relay.acts.single.$1, 'session_mark');
      expect(relay.acts.single.$2, {
        'args': {'id': id, 'mark': 'done'},
      });
      await tester.tap(find.byKey(const ValueKey('col-done')));
      await tester.pumpAndSettle();
      expect(tile, findsOneWidget);
      expect(button, findsNothing);
      relay.gate!.complete();
      await tester.pumpAndSettle();
      expect(tile, findsOneWidget);
    });

    testWidgets('a refusal puts it back and says why', (tester) async {
      final relay = await show(tester);
      relay.outcomes['session_mark'] = const RelayOk({
        'ok': false,
        'refused': true,
        'summary': 'unknown session',
      });
      await tester.tap(button);
      await tester.pumpAndSettle();
      expect(tile, findsOneWidget);
      expect(button, findsOneWidget);
      expect(find.text('unknown session'), findsOneWidget);
    });
  });

  // kuhy, 2026-12-23: a card at work sat in Done, its chat still moving. The
  // server never had it there; a tap it never answered draws just that.
  testWidgets('a tap the PC never answers does not hold the card in Done', (
    tester,
  ) async {
    pixel6a(tester);
    final relay = HttpRelay(
      client: MockClient((ask) {
        if (ask.method == 'POST') return Completer<http.Response>().future;
        final body = ask.url.path == '/api/board' ? _board : const {};
        return Future.value(http.Response(jsonEncode(body), 200));
      }),
      base: Uri.parse('http://127.0.0.1:8786/'),
      csrf: 'x',
    );
    await tester.pumpWidget(
      MaterialApp(
        theme: buildDarkTheme(),
        home: Scaffold(
          body: SafeArea(child: BoardPage(relay: relay)),
        ),
      ),
    );
    Future<void> seconds(int n) async {
      for (var i = 0; i < n; i++) {
        await tester.pump(const Duration(seconds: 1));
      }
    }

    await seconds(2);
    await tester.tap(find.byKey(const ValueKey('card-b1')));
    await seconds(2);
    await tester.tap(find.byKey(const ValueKey('action-done-manually')));
    await seconds(2);
    expect(find.byKey(const ValueKey('card-b1')), findsNothing);
    await seconds(40);
    expect(find.byKey(const ValueKey('card-b1')), findsOneWidget);
    expect(find.byKey(const Key('board-failure')), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    await seconds(60);
  });
}
