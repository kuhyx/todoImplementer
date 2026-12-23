// kuhy, 2026-12-23: a card link loads within 1 s: its sheet is there with the
// board's first frame, without the 250 ms slide of a tapped one.
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/board/first_picture.dart';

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

  testWidgets('the first picture already shows the linked card', (
    tester,
  ) async {
    pixel6a(tester);
    tester.binding.resetFirstFrameSent();
    firstPicture.hold();
    final relay = FakeRelay();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: BoardPage(relay: relay, openCard: ValueNotifier('c1')),
        ),
      ),
    );
    expect(tester.binding.sendFramesToEngine, isFalse); // no loader drawn
    relay.push(
      boardJson([
        card('c1', actions: [action('send')]),
      ]),
    );
    while (!tester.binding.sendFramesToEngine) {
      expect(find.byKey(const Key('send-text')), findsNothing);
      await tester.pump();
    }
    await tester.pump();
    expect(find.byKey(const Key('send-text')), findsOneWidget);
    await tester.pumpAndSettle();
  });

  testWidgets('without a link the board is the first picture', (tester) async {
    pixel6a(tester);
    tester.binding.resetFirstFrameSent();
    firstPicture.hold();
    final relay = FakeRelay();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: BoardPage(relay: relay)),
      ),
    );
    expect(tester.binding.sendFramesToEngine, isFalse);
    relay.push(boardJson([card('c1')]));
    await tester.pump();
    await tester.pump();
    expect(tester.binding.sendFramesToEngine, isTrue);
    await tester.pumpAndSettle();
  });

  testWidgets('a slow PC still gets its loader', (tester) async {
    tester.binding.resetFirstFrameSent();
    firstPicture.hold();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: BoardPage(relay: FakeRelay())),
      ),
    );
    expect(tester.binding.sendFramesToEngine, isFalse);
    await tester.pump(const Duration(milliseconds: 400));
    expect(tester.binding.sendFramesToEngine, isTrue);
    expect(find.byType(CircularProgressIndicator), findsOneWidget);
  });
}
