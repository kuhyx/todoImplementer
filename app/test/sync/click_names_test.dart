// What a click on the PC page hit, for the activity tracker (687e4300-0): the
// name of the button, never what is typed.
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/sync/click_names.dart';

void main() {
  final page = Uri.parse('http://127.0.0.1:8786/usage');

  testWidgets('each click says what it hit', (tester) async {
    final said = <String>[];
    final stop = tellClicks(
      page,
      client: MockClient((r) async {
        expect('${r.url}', 'http://127.0.0.1:8816/api/clicked');
        final body = jsonDecode(r.body) as Map<String, dynamic>;
        final late =
            DateTime.now().millisecondsSinceEpoch / 1000 - (body['t'] as num);
        expect(late, inInclusiveRange(0, 5));
        said.add(body['label'] as String);
        return http.Response('{"ok":true}', 200);
      }),
    );
    addTearDown(stop);
    final words = TextEditingController(text: 'my secret words');
    addTearDown(words.dispose);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: Column(
            children: [
              IconButton(
                tooltip: 'Filter',
                onPressed: () {},
                icon: const Icon(Icons.filter_list),
              ),
              Tooltip(
                message: 'Done',
                child: InkWell(onTap: () {}, child: const Text('414')),
              ),
              InkWell(
                key: const Key('tile'),
                onTap: () {},
                child: const Padding(
                  padding: EdgeInsets.all(20),
                  child: Row(
                    children: [
                      Icon(Icons.star),
                      Text('foss-audit'),
                      Text('2m'),
                    ],
                  ),
                ),
              ),
              GestureDetector(
                onTap: () {},
                child: const Icon(
                  Icons.star,
                  key: Key('star'),
                  semanticLabel: 'Star',
                ),
              ),
              Semantics(
                label: 'Row of one',
                child: GestureDetector(
                  onTap: () {},
                  child: const Icon(Icons.add, key: Key('add')),
                ),
              ),
              GestureDetector(
                onTap: () {},
                child: const Icon(Icons.close, key: Key('bare')),
              ),
              TextField(controller: words),
              const Text('only text'),
            ],
          ),
        ),
      ),
    );
    await tester.tap(find.byType(IconButton));
    await tester.tap(find.text('414'));
    await tester.tapAt(
      tester.getTopLeft(find.byKey(const Key('tile'))) + const Offset(5, 5),
    );
    await tester.tap(find.byKey(const Key('star')));
    await tester.tap(find.byKey(const Key('add')));
    await tester.tap(find.byKey(const Key('bare')));
    await tester.tap(find.byType(TextField));
    await tester.tap(find.text('only text'));
    await tester.pumpAndSettle();
    expect(said, [
      'Filter',
      'Done',
      'foss-audit',
      'Star',
      'Row of one',
      'no name',
      'text field',
      'nothing to click',
    ]);
  });

  testWidgets('a tap area as big as the page is no button', (tester) async {
    final said = <String>[];
    final stop = tellClicks(
      page,
      client: MockClient((r) async {
        said.add(
          (jsonDecode(r.body) as Map<String, dynamic>)['label'] as String,
        );
        throw http.ClientException('no tracker runs');
      }),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: GestureDetector(
          onTap: () {},
          child: const Scaffold(body: Center(child: Text('the board'))),
        ),
      ),
    );
    await tester.tapAt(const Offset(20, 20));
    expect(said, ['nothing to click']);
    stop();
    await tester.tapAt(const Offset(20, 20));
    expect(said, hasLength(1));
  });

  testWidgets('a page from another PC tells nothing', (tester) async {
    tellClicks(
      Uri.parse('https://board.example/'),
      client: MockClient(
        (_) async => fail('asked for the tracker of another PC'),
      ),
    )();
    tellClicks(
      Uri.parse('https://board.example/'),
      client: MockClient((_) async => fail('told')),
    );
    await tester.pumpWidget(const MaterialApp(home: Text('a')));
    await tester.tap(find.text('a'));
  });
}
