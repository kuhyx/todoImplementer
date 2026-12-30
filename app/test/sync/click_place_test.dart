// Where a click landed that hit no button (d3d75841-0): on which card, in
// which column, and what was the nearest thing with a name.
import 'dart:convert';

import 'package:design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/sync/click_names.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/board/card_sheet.dart';
import 'package:todo_implementer/ui/click_place.dart';

import '../support/fakes.dart';

void main() {
  late List<Map<String, dynamic>> said;

  void listen() {
    said = [];
    final stop = tellClicks(
      Uri.parse('http://127.0.0.1:8786/'),
      client: MockClient((r) async {
        said.add(jsonDecode(r.body) as Map<String, dynamic>);
        return http.Response('{"ok":true}', 200);
      }),
    );
    addTearDown(stop);
  }

  Widget at(double x, double y, double w, double h, Widget child) =>
      Positioned(left: x, top: y, width: w, height: h, child: child);

  Map<String, dynamic> where() => said.single['where'] as Map<String, dynamic>;

  Future<void> show(WidgetTester tester, List<Widget> children) {
    listen();
    return tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: Stack(children: children)),
      ),
    );
  }

  testWidgets('a dead spot of a card names the card, its column and the '
      'nearest button', (tester) async {
    await show(tester, [
      at(
        100,
        50,
        400,
        500,
        ClickPlace.column(
          'Needs you',
          child: Stack(
            children: [
              at(
                20,
                30,
                200,
                100,
                const ClickPlace.card('Fix the login', child: SizedBox()),
              ),
              at(
                20,
                300,
                100,
                40,
                TextButton(onPressed: () {}, child: const Text('Start')),
              ),
              at(
                260,
                30,
                100,
                40,
                TextButton(onPressed: () {}, child: const Text('Later')),
              ),
            ],
          ),
        ),
      ),
    ]);
    // 150, 60 inside the card; Later is 90 px to the right and 20 px up
    await tester.tapAt(const Offset(270, 140));
    expect(said.single['label'], 'nothing to click');
    expect(where(), {
      'card': 'Fix the login',
      'column': 'Needs you',
      'near': 'Later',
      'away': 92,
      'x': 150,
      'y': 60,
      'w': 200,
      'h': 100,
    });
  });

  testWidgets('off the cards the position is in the column, off the columns '
      'in the page', (tester) async {
    await show(tester, [
      at(100, 50, 300, 400, const ClickPlace.column('Done', child: SizedBox())),
    ]);
    await tester.tapAt(const Offset(110, 70));
    expect(where(), {'column': 'Done', 'x': 10, 'y': 20, 'w': 300, 'h': 400});
    said.clear();
    await tester.tapAt(const Offset(700, 500));
    expect(where(), {'x': 700, 'y': 500, 'w': 800, 'h': 600});
  });

  testWidgets('a button that is off counts as near, one without a name or '
      'behind a sheet does not', (tester) async {
    await show(tester, [
      at(
        100,
        100,
        48,
        48,
        const IconButton(
          tooltip: 'Send',
          onPressed: null,
          icon: Icon(Icons.send),
        ),
      ),
      at(
        300,
        100,
        48,
        48,
        GestureDetector(onTap: () {}, child: const Icon(Icons.close)),
      ),
      at(
        500,
        100,
        48,
        48,
        IconButton(
          tooltip: 'Covered',
          onPressed: () {},
          icon: const Icon(Icons.add),
        ),
      ),
      at(480, 80, 100, 100, const ColoredBox(color: Colors.black)),
    ]);
    await tester.tapAt(const Offset(124, 124));
    expect(where(), containsPair('near', 'Send'));
    expect(where(), containsPair('away', 0));
    said.clear();
    await tester.tapAt(const Offset(480, 200));
    expect(where(), containsPair('near', 'Send'));
  });

  testWidgets('a tile is near its rounded corner, which takes no click', (
    tester,
  ) async {
    await show(tester, [
      at(
        100,
        100,
        200,
        100,
        Card(
          margin: EdgeInsets.zero,
          clipBehavior: Clip.antiAlias,
          child: InkWell(onTap: () {}, child: const Text('Tile')),
        ),
      ),
    ]);
    await tester.tapAt(const Offset(304, 204));
    expect(where(), containsPair('near', 'Tile'));
    expect(where(), containsPair('away', 6));
  });

  testWidgets('a text field near the click never says what it holds', (
    tester,
  ) async {
    final words = TextEditingController(text: 'my secret words');
    addTearDown(words.dispose);
    await show(tester, [at(100, 100, 200, 50, TextField(controller: words))]);
    await tester.tapAt(const Offset(200, 170));
    expect(where(), containsPair('near', 'text field'));
    expect(jsonEncode(said), isNot(contains('secret')));
  });

  testWidgets('the strip over an open card is a part of it', (tester) async {
    await show(tester, [const SizedBox()]);
    final page = tester.element(find.byType(Scaffold));
    showModalBottomSheet<void>(
      context: page,
      isScrollControlled: true,
      constraints: const BoxConstraints(),
      showDragHandle: true,
      builder: (_) => const ClickPlace.open(
        'Fix the login',
        child: SizedBox(height: 300, width: double.infinity),
      ),
    ).ignore();
    await tester.pumpAndSettle();
    final sheet = tester.getTopLeft(find.byType(ClickPlace));
    await tester.tapAt(sheet + const Offset(30, -20));
    expect(where(), {
      'card': 'Fix the login',
      'open': true,
      'x': 30,
      'y': -20,
      'w': 800,
      'h': 300,
      // Material's handle names itself for a screen reader.
      'near': isA<String>(),
      'away': isA<int>(),
    });
    said.clear();
    await tester.tapAt(const Offset(30, 40)); // beside the sheet: closes it
    expect(where().keys, isNot(contains('card')));
    await tester.pumpAndSettle();
    expect(find.byType(ClickPlace), findsNothing);
  });

  testWidgets('a place takes no tap from what lies under it', (tester) async {
    var taps = 0;
    await show(tester, [
      at(
        0,
        0,
        200,
        200,
        GestureDetector(onTap: () => taps++, child: const Text('Under')),
      ),
      at(0, 0, 200, 200, const ClickPlace.column('Done', child: SizedBox())),
    ]);
    await tester.tapAt(const Offset(5, 5));
    expect(taps, 1);
    expect(said.single, containsPair('label', 'Under'));
    expect(said.single, isNot(contains('where')));
  });

  testWidgets('on the board an empty column and an open card say so', (
    tester,
  ) async {
    tester.view
      ..physicalSize = const Size(1400, 900)
      ..devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    listen();
    final relay = FakeRelay();
    await tester.pumpWidget(
      MaterialApp(
        theme: buildDarkTheme(),
        home: Scaffold(body: BoardPage(relay: relay)),
      ),
    );
    final c = {
      ...card('c1', column: 'needs_you', status: 'needs_you'),
      'short': 'Fix the login',
    };
    relay.push(boardJson([c]));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('side-running')));
    expect(where(), containsPair('column', 'running'));
    said.clear();
    await tester.tap(find.byKey(const ValueKey('card-c1')));
    await tester.pumpAndSettle();
    expect(said.single, isNot(contains('where')));
    said.clear();
    await tester.tapAt(
      tester.getTopLeft(find.byType(CardSheet)) + const Offset(30, -20),
    );
    // the name its tile shows, not the full title
    expect(where(), containsPair('card', 'Fix the login'));
    expect(where(), containsPair('open', true));
  });
}
