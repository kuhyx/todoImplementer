// kuhy, 2026-12-23: "the prompt should stay drafted even when everything
// fails so I can revisit it": the editor of a card's part keeps its title and
// text until a save is accepted or the editor's own cancel.
import 'package:design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/board/new_task_draft.dart';
import 'package:todo_implementer/ui/board/part_edit.dart';

import '../support/fakes.dart';

const _p = 'aaaa1111-0';
const _q = 'aaaa1111-1';
const _badToken = RelayFailed(code: 'forbidden', error: 'bad token');

Finder _key(String k) => find.byKey(ValueKey(k));

Json _card() => card('c1')
  ..['parts'] = [
    for (final id in [_p, _q])
      {
        'id': id,
        'title': 'Title $id',
        'state': 'todo',
        'steps': null,
        'edit': {'enabled': true, 'reason': null},
      },
  ];

/// What a read of the card answers: [body] is the first part's text.
void _detail(FakeRelay relay, String body) =>
    relay.outcomes['task_detail'] = RelayOk({
      'card': {
        ..._card(),
        'parts': [
          for (final part in _card()['parts'] as List<Json>)
            {...part, 'body': part['id'] == _p ? body : 'other'},
        ],
      },
    });

Future<FakeRelay> _pump(WidgetTester tester) async {
  pixel6a(tester);
  final relay = FakeRelay();
  _detail(relay, 'old text');
  await tester.pumpWidget(
    MaterialApp(
      theme: buildDarkTheme(),
      home: Scaffold(body: BoardPage(relay: relay)),
    ),
  );
  relay.push(boardJson([_card()]));
  await tester.pumpAndSettle();
  return relay;
}

Future<void> _tap(WidgetTester tester, String key) async {
  await tester.ensureVisible(_key(key));
  await tester.tap(_key(key));
  await tester.pumpAndSettle();
}

/// Closes the card and opens its first part's editor again.
Future<void> _reopen(WidgetTester tester) async {
  Navigator.of(tester.element(_key('part-name-$_p'))).pop();
  await tester.pumpAndSettle();
  expect(_key('part-name-$_p'), findsNothing);
  await _tap(tester, 'card-c1');
  await _tap(tester, 'part-edit-$_p');
}

List<String> _texts(WidgetTester tester, [String part = _p]) => [
  for (final k in ['part-title-$part', 'part-body-$part'])
    tester.widget<TextField>(_key(k)).controller!.text,
];

Future<void> _write(WidgetTester tester) async {
  await _tap(tester, 'card-c1');
  await _tap(tester, 'part-edit-$_p');
  await tester.enterText(_key('part-title-$_p'), 'New title');
  await tester.enterText(_key('part-body-$_p'), 'a hefty text');
}

const _mine = ['New title', 'a hefty text'];
const _own = ['Title $_p', 'old text'];

void main() {
  testWidgets('a refused save is kept over the close; an accepted one is not', (
    tester,
  ) async {
    final relay = await _pump(tester);
    relay.outcomes['task_part_edit'] = _badToken;
    await _write(tester);
    await _tap(tester, 'part-save-$_p');
    expect(_texts(tester), _mine);
    await _reopen(tester);
    expect(_texts(tester), _mine);
    expect(find.text(kPartMoved), findsNothing);
    relay.outcomes.remove('task_part_edit');
    await _tap(tester, 'part-save-$_p');
    await _reopen(tester);
    expect(_texts(tester), _own);
  });

  testWidgets('another part has its own draft; cancel drops one', (
    tester,
  ) async {
    await _pump(tester);
    await _write(tester);
    await _tap(tester, 'part-edit-$_q');
    expect(_texts(tester, _q), ['Title $_q', 'other']);
    await _tap(tester, 'part-edit-$_p');
    expect(_texts(tester), _mine);
    await _tap(tester, 'part-cancel-$_p');
    await _reopen(tester);
    expect(_texts(tester), _own);
  });

  testWidgets('the draft opens while the PC does not answer', (tester) async {
    final relay = await _pump(tester);
    await _write(tester);
    relay.outcomes['task_detail'] = _badToken;
    await _reopen(tester);
    expect(_texts(tester), _mine);
    expect(_key('part-failure'), findsOneWidget);
  });

  testWidgets('a part changed since the draft was begun says so', (
    tester,
  ) async {
    final relay = await _pump(tester);
    await _write(tester);
    _detail(relay, 'newer text');
    for (var i = 0; i < 2; i++) {
      await _reopen(tester);
      expect(_texts(tester), _mine);
      expect(find.text(kPartMoved), findsOneWidget);
    }
    await _tap(tester, 'part-cancel-$_p');
    await _tap(tester, 'part-edit-$_p');
    expect(_texts(tester), ['Title $_p', 'newer text']);
    expect(find.text(kPartMoved), findsNothing);
  });

  testWidgets('a damaged draft is no draft', (tester) async {
    await messageDrafts('part.c1.$_p')
        .saveState(const NewTaskDraft(text: '{"now":', picked: []));
    await _pump(tester);
    await _tap(tester, 'card-c1');
    await _tap(tester, 'part-edit-$_p');
    expect(_texts(tester), _own);
  });
}
