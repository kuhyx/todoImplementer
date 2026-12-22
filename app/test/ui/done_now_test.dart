// kuhy, 2026-12-22: "clicking done (the double checkmark) requires me to hold
// it and is not instant, it should trigger and process within 100ms". One
// tap closes the sheet and the card sits in Done before the PC answers; a
// refusal puts it back.
import 'package:design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/done_now.dart';
import 'package:todo_implementer/sync/board_relay.dart';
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
    final counts = {for (final c in board.columns) c.id: c.count};
    expect((counts['backlog'], counts['done']), (1, 1));
    expect(stillPending(board, {'b1'}), isEmpty);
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
}
