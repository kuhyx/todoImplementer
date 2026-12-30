import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/board_view.dart';
import 'package:todo_implementer/ui/board/card_tile.dart';

final _noon = DateTime(2023, 11, 14, 12).millisecondsSinceEpoch ~/ 1000;

TaskCard _done(String title, {String? repo, Map<String, int>? umbrella}) =>
    TaskCard.fromJson({
      'id': 'aaaaaaaa-0',
      'title': title,
      'repo': repo,
      'priority': 'medium',
      'status': 'done_manually',
      'column': 'done',
      'current': 'done manually',
      'updated': _noon,
      'umbrella': umbrella,
      'actions': const <Object>[],
    });

void main() {
  test('the day of a finished note, with the year when it is another', () {
    expect(dayOf(_noon, DateTime(2023, 12, 30)), '14 Nov');
    expect(dayOf(_noon, DateTime(2026)), '14 Nov 2023');
    expect(dayOf(null, DateTime(2026)), '');
  });

  test('the line of a Done card is its repo or its day, never its status', () {
    expect(cardLine(_done('Fix it +3 more', repo: 'kuhyx/demo')), 'demo');
    expect(cardLine(_done('demo', repo: 'kuhyx/demo')), '');
    final auto = _done('Fix kartka +3 more', umbrella: {'done': 4, 'total': 4});
    expect(cardLine(auto), '14 Nov 2023');
    expect(cardLine(_done('an idea')), '');
  });

  testWidgets('done manually is a glyph with a tooltip, not a line of text', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Center(
          child: SizedBox.square(
            dimension: 160,
            child: CardTile(
              card: _done('Fix it +3 more', repo: 'kuhyx/demo'),
              onOpen: () {},
            ),
          ),
        ),
      ),
    );
    expect(find.text('Fix it +3 more'), findsOneWidget);
    expect(find.text('demo'), findsOneWidget);
    expect(find.text('done manually'), findsNothing);
    expect(find.byTooltip('done manually'), findsOneWidget);
    expect(find.byIcon(Icons.done_all), findsOneWidget);
  });
}
