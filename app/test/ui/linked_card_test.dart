// kuhy, 2026-12-23: a card link loads within 1 s: its sheet is there with the
// board's first frame, without the 250 ms slide of a tapped one.
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/ui/board/board_page.dart';

import '../support/fakes.dart';

void main() {
  testWidgets('a linked card shows without the slide', (tester) async {
    pixel6a(tester);
    final relay = FakeRelay();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: BoardPage(relay: relay, openCard: ValueNotifier('c1')),
        ),
      ),
    );
    relay.push(
      boardJson([
        card('c1', actions: [action('send')]),
      ]),
    );
    for (var i = 0; i < 4; i++) {
      await tester.pump(); // no time passes
    }
    final at = tester.getRect(find.byKey(const Key('send-text')));
    await tester.pumpAndSettle();
    expect(tester.getRect(find.byKey(const Key('send-text'))), at);
  });
}
