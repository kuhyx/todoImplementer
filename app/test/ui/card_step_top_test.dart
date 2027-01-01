// A running card's step line (d169c86d-0) and the strip that closes an open
// card (d169c86d-1).
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/ui/board/card_tile.dart';
import 'package:todo_implementer/ui/board/card_top.dart';

import '../support/fakes.dart';

void main() {
  testWidgets('a running tile shows its step, and a bar with a plan', (
    tester,
  ) async {
    Future<void> show(Map<String, dynamic> step) => tester.pumpWidget(
      MaterialApp(
        home: Center(
          child: SizedBox(
            width: 170,
            height: 111, // the shortest cell of a phone
            child: CardTile(
              card: TaskCard.fromJson({
                ...card('r1', column: 'running', status: 'working'),
                'title': 'A title that is long enough to take three lines here',
                'step': step,
              }),
              onOpen: () {},
            ),
          ),
        ),
      ),
    );
    await show({'n': 3, 'of': 7, 'text': 'running tests'});
    expect(find.text('3/7 running tests'), findsOneWidget);
    final bar = tester.widget<LinearProgressIndicator>(
      find.byType(LinearProgressIndicator),
    );
    expect(bar.value, 3 / 7);
    expect(tester.takeException(), isNull);
    await show({'text': 'Reading board.dart'});
    expect(find.text('Reading board.dart'), findsOneWidget);
    expect(find.byType(LinearProgressIndicator), findsNothing);
  });

  testWidgets('the top strip closes, its buttons and a double click do not', (
    tester,
  ) async {
    var pressed = 0;
    await tester.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (context) => TextButton(
            onPressed: () => showModalBottomSheet<void>(
              context: context,
              isScrollControlled: true,
              builder: (_) => CardTop(
                child: Column(
                  children: [
                    TextButton(
                      onPressed: () => pressed++,
                      child: const Text('real'),
                    ),
                    const Expanded(child: SelectableText('body\nmore\nend')),
                  ],
                ),
              ),
            ),
            child: const Text('open'),
          ),
        ),
      ),
    );
    Future<void> open() async {
      await tester.tap(find.text('open'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 250));
    }

    final strip = find.byType(CardTop);
    await open();
    await tester.tapAt(tester.getTopLeft(strip) + const Offset(40, 20));
    await tester.pumpAndSettle();
    expect(strip, findsOneWidget); // the second half of a double click
    await tester.tap(find.text('real'));
    await tester.tapAt(tester.getTopLeft(strip) + const Offset(40, 130));
    await tester.pumpAndSettle();
    expect((pressed, strip.evaluate().length), (1, 1));
    await tester.tapAt(tester.getTopLeft(strip) + const Offset(40, 90));
    await tester.pumpAndSettle();
    expect(strip, findsNothing);
    await open();
    await tester.pumpAndSettle(const Duration(milliseconds: 100));
    final text = find.text('body\nmore\nend');
    final word = tester.getTopLeft(text) + const Offset(8, 2);
    expect(word.dy - tester.getTopLeft(strip).dy, lessThan(CardTop.height));
    await tester.dragFrom(word, const Offset(40, 0)); // selects
    await tester.pumpAndSettle();
    expect(strip, findsOneWidget);
    await tester.tapAt(word); // text is no button
    await tester.pumpAndSettle();
    expect(strip, findsNothing);
    await open();
    await tester.pump(const Duration(milliseconds: 100));
    final close = find.byKey(const Key('sheet-close'));
    expect(tester.getSize(close).shortestSide, greaterThanOrEqualTo(48));
    await tester.tap(close);
    await tester.pumpAndSettle();
    expect(strip, findsNothing);
  });
}
