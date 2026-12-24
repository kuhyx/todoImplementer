// A hidden tab does no work of its own (kuhy, 2026-12-24: battery): the
// board still hears the PC but is not drawn, and no animation runs. The
// sessions page takes no list: board_sessions_test.dart.
import 'package:design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/shell/shell.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/sessions/sessions_page.dart';

import '../support/fakes.dart';
import '../support/session_fakes.dart';

Json _board(String id) => boardJson([
  card(id, column: 'running', status: 'working', repo: 'kuhyx/other'),
]);

Finder _card(String id) =>
    find.byKey(ValueKey('card-$id'), skipOffstage: false);

void main() {
  testWidgets('a hidden tab stops, a shown one catches up', (tester) async {
    pixel6a(tester);
    final relay = FakeRelay();
    final feed = FakeSessionsFeed();
    await tester.pumpWidget(
      MaterialApp(
        theme: buildDarkTheme(),
        home: Shell(
          board: BoardPage(relay: relay),
          sessions: SessionsPage(
            feed: feed.feed,
            relay: relay,
            clock: () => sessionsNow,
          ),
        ),
      ),
    );
    Future<void> tab(String name) async {
      await tester.tap(find.byKey(ValueKey('nav-$name')));
      await tester.pump();
      await tester.pump(const Duration(seconds: 1));
    }

    relay.push(_board('c1'));
    await tester.pump();
    expect(_card('c1'), findsOneWidget);

    await tab('sessions');
    relay.push(_board('c2'));
    await tester.pump();
    expect(relay.boardsOut.hasListener, isTrue);
    expect(_card('c2'), findsNothing, reason: 'the hidden board is not drawn');

    await tab('board');
    expect(_card('c2'), findsOneWidget);
    expect(
      TickerMode.valuesOf(
        tester.element(find.byType(SessionsPage, skipOffstage: false)),
      ).enabled,
      isFalse,
    );
  });

  test('a row that did not change is not parsed again', () {
    var made = 0;
    final parse = perRow((row) => '${row['id']}${made++}');
    final row = <String, dynamic>{'id': 'a'};
    expect([parse(row), parse(row)], ['a0', 'a0']);
    expect(parse({...row}), 'a1');
  });
}
