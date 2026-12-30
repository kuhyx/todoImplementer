import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/board_view.dart';
import 'package:todo_implementer/ui/board/card_tile.dart';

final _noon = DateTime(2023, 11, 14, 12).millisecondsSinceEpoch ~/ 1000;

TaskCard _done(
  String title, {
  String? short,
  String? repo,
  Map<String, int>? umbrella,
}) => TaskCard.fromJson({
  'id': 'aaaaaaaa-0',
  'title': title,
  'short': ?short,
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

  // kuhy, 2026-12-30 (1de3f57c-0): his typed text was cut off on the tiles.
  test('a tile says the short title, the open sheet the full one', () {
    final typed = _done(
      'every single app that creates any kind of tasks should',
      short: 'demo: Cap task steps at 15 minutes',
      repo: 'kuhyx/demo',
    );
    expect(typed.name, 'demo: Cap task steps at 15 minutes');
    expect(typed.heading, startsWith('every single app'));
    expect(cardLine(typed), ''); // the title says the repo
    expect(searchTexts((card: typed, session: null)), contains(typed.title));
    final repo = _done('demo', short: 'Fix it +1 more', repo: 'kuhyx/demo');
    expect((repo.name, repo.heading), ('Fix it +1 more', 'Fix it +1 more'));
    expect(cardLine(repo), 'demo');
    expect(_done('Fix it', repo: 'kuhyx/demo').name, 'Fix it'); // no short one
  });

  testWidgets('a long text shows only its short title', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Center(
          child: SizedBox.square(
            dimension: 160,
            child: CardTile(
              card: _done('his whole typed text', short: 'Fix it'),
              onOpen: () {},
            ),
          ),
        ),
      ),
    );
    expect(find.text('Fix it'), findsOneWidget);
    expect(find.text('his whole typed text'), findsNothing);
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
