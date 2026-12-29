import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/load_progress.dart';

import '../support/fakes.dart';

const Json _open = {'enabled': true, 'reason': null};
const Json _done = {'enabled': false, 'reason': 'ticked: Ship closes it'};

Json _part(
  String id,
  String title,
  Json edit, {
  String? body,
  String state = 'todo',
}) => {
  'id': id,
  'title': title,
  'state': state,
  'steps': null,
  'edit': edit,
  'body': ?body,
};

final List<Json> _parts = [
  _part('aaaa1111-0', 'Old title', _open),
  _part('aaaa1111-1', 'Shipped', _done),
];

/// Pumps a board with one backlog repo card holding [_parts], opens its sheet.
Future<FakeRelay> _sheet(
  WidgetTester tester, {
  List<Json>? parts,
  List<Json> actions = const [],
}) async {
  pixel6a(tester);
  final relay = FakeRelay();
  final c = card('c1', actions: actions)..['parts'] = parts ?? _parts;
  const bodies = {'aaaa1111-0': 'old text', 'aaaa1111-1': 'x'};
  // the sheet reads the card's detail as it opens: the same card, with texts
  relay.outcomes['task_detail'] = RelayOk({
    'card': {
      ...c,
      'parts': [
        for (final p in c['parts'] as List<Json>)
          {...p, 'body': p['body'] ?? bodies[p['id']] ?? ''},
      ],
    },
  });
  await tester.pumpWidget(
    MaterialApp(
      theme: buildDarkTheme(),
      home: Scaffold(body: BoardPage(relay: relay)),
    ),
  );
  relay.push(boardJson([c]));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const ValueKey('card-c1')));
  await tester.pumpAndSettle();
  relay.sent.clear(); // that opening read is the sheet's, not the editor's
  return relay;
}

Finder _key(String k) => find.byKey(ValueKey(k));

String? _name(WidgetTester tester, String id) =>
    tester.widget<Text>(_key('part-name-$id')).data;

void main() {
  testWidgets('only the part the Activity app suggested has a bulb', (
    tester,
  ) async {
    await _sheet(
      tester,
      parts: [
        _part('aaaa1111-0', 'His own', _open),
        {..._part('aaaa1111-1', 'An idea', _open), 'suggested': true},
      ],
    );
    final bulb = find.byIcon(Icons.lightbulb_outline);
    expect(bulb, findsOneWidget);
    expect(
      tester.getCenter(bulb).dy,
      closeTo(tester.getCenter(_key('part-name-aaaa1111-1')).dy, 1),
    );
  });

  testWidgets('a pencil per part; a locked one says why and cannot open', (
    tester,
  ) async {
    final relay = await _sheet(tester);
    final locked = tester.widget<IconButton>(_key('part-edit-aaaa1111-1'));
    expect(locked.onPressed, isNull);
    expect(
      find.bySemanticsLabel('Edit Shipped: ticked: Ship closes it'),
      findsOneWidget,
    );
    expect(
      tester.widget<IconButton>(_key('part-edit-aaaa1111-0')).onPressed,
      isNotNull,
    );
    expect(_name(tester, 'aaaa1111-0'), 'Old title');
    expect(relay.sent, isEmpty);
  });

  testWidgets('[T2682] a built part is locked like a done one', (tester) async {
    const reason = 'built: not on the device yet, Ship deploys it';
    final relay = await _sheet(
      tester,
      parts: [
        _part('aaaa1111-0', 'Old title', _open),
        _part('aaaa1111-1', 'Built', const {
          'enabled': false,
          'reason': reason,
        }, state: 'built'),
      ],
    );
    final locked = tester.widget<IconButton>(_key('part-edit-aaaa1111-1'));
    expect(locked.onPressed, isNull);
    expect(find.bySemanticsLabel('Edit Built: $reason'), findsOneWidget);
    await tester.tap(_key('part-edit-reason-aaaa1111-1'));
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.text(reason), findsOneWidget); // a tap shows why (C20)
    await tester.pump(const Duration(seconds: 9));
    await tester.pumpAndSettle();
    expect(find.text(reason), findsNothing);
    expect(relay.sent, isEmpty);
  });

  testWidgets('opens prefilled from the detail, shows the title at once', (
    tester,
  ) async {
    final relay = await _sheet(tester);
    await tester.tap(_key('part-edit-aaaa1111-0'));
    await tester.pumpAndSettle();
    expect(relay.sent.single.$1, 'task_detail');
    final title = tester.widget<TextField>(_key('part-title-aaaa1111-0'));
    final body = tester.widget<TextField>(_key('part-body-aaaa1111-0'));
    expect(
      [title.controller!.text, body.controller!.text],
      ['Old title', 'old text'],
    );
    await tester.enterText(_key('part-title-aaaa1111-0'), 'New title');
    await tester.enterText(_key('part-body-aaaa1111-0'), 'new text');
    relay.gate = Completer<void>();
    await tester.tap(_key('part-save-aaaa1111-0'));
    await tester.pump();
    expect(_name(tester, 'aaaa1111-0'), 'New title');
    expect(find.byType(LoadProgress), findsOneWidget);
    relay.gate!.complete();
    await tester.pumpAndSettle();
    expect(relay.sent.last.$1, 'task_part_edit');
    expect(relay.sent.last.$2, {
      'card': 'c1',
      'args': {'part': 'aaaa1111-0', 'title': 'New title', 'body': 'new text'},
    });
    expect(_key('part-title-aaaa1111-0'), findsNothing);
    expect(_name(tester, 'aaaa1111-0'), 'New title');
  });

  testWidgets('a refusal puts the old title back and shows its glyph', (
    tester,
  ) async {
    final relay = await _sheet(tester);
    relay.outcomes['task_part_edit'] = const RelayFailed(
      code: 'disabled',
      error: 'the run is on this part',
    );
    await tester.tap(_key('part-edit-aaaa1111-0'));
    await tester.pumpAndSettle();
    await tester.enterText(_key('part-title-aaaa1111-0'), 'Nope');
    await tester.tap(_key('part-save-aaaa1111-0'));
    await tester.pumpAndSettle();
    expect(_name(tester, 'aaaa1111-0'), 'Old title');
    expect(_key('part-failure'), findsOneWidget);
    expect(_key('part-title-aaaa1111-0'), findsOneWidget);
  });

  testWidgets('an empty title sends nothing; cancel closes the editor', (
    tester,
  ) async {
    final relay = await _sheet(tester);
    await tester.tap(_key('part-edit-aaaa1111-0'));
    await tester.pumpAndSettle();
    await tester.enterText(_key('part-title-aaaa1111-0'), '  ');
    await tester.tap(_key('part-save-aaaa1111-0'));
    await tester.pumpAndSettle();
    expect(relay.sent.map((s) => s.$1), ['task_detail']);
    await tester.tap(_key('part-cancel-aaaa1111-0'));
    await tester.pumpAndSettle();
    expect(_key('part-title-aaaa1111-0'), findsNothing);
  });

  testWidgets('a detail that does not come opens no editor', (tester) async {
    final relay = await _sheet(tester);
    relay.outcomes['task_detail'] = const RelayFailed(
      code: 'timeout',
      error: 'no task_detail',
      retry: true,
    );
    await tester.tap(_key('part-edit-aaaa1111-0'));
    await tester.pumpAndSettle();
    expect(_key('part-title-aaaa1111-0'), findsNothing);
    expect(_key('part-failure'), findsOneWidget);
  });

  testWidgets(
    '[T2614] shows the title without image markdown, edits the source',
    (tester) async {
      const source =
          'Fix ![](https://kuhy-cloud.duckdns.org/todo-images/f1/1.jpg)';
      await _sheet(
        tester,
        parts: [
          {..._part('aaaa1111-0', 'Fix', _open), 'title_source': source},
          _part('aaaa1111-1', 'Shipped', _done),
        ],
      );
      expect(_name(tester, 'aaaa1111-0'), 'Fix');
      await tester.tap(_key('part-edit-aaaa1111-0'));
      await tester.pumpAndSettle();
      final title = tester.widget<TextField>(_key('part-title-aaaa1111-0'));
      expect(title.controller!.text, source);
    },
  );

  testWidgets(
    '[T2619] a saved source shows the server title, not image markdown',
    (tester) async {
      const source =
          'Fix ![](https://kuhy-cloud.duckdns.org/todo-images/f1/1.jpg)';
      final relay = await _sheet(
        tester,
        parts: [
          {..._part('aaaa1111-0', 'Fix', _open), 'title_source': source},
          _part('aaaa1111-1', 'Shipped', _done),
        ],
      );
      relay.outcomes['task_part_edit'] = const RelayOk({});
      await tester.tap(_key('part-edit-aaaa1111-0'));
      await tester.pumpAndSettle();
      await tester.tap(_key('part-save-aaaa1111-0'));
      await tester.pumpAndSettle();
      expect(relay.sent.last.$1, 'task_part_edit');
      expect(_name(tester, 'aaaa1111-0'), 'Fix'); // live C12p: stayed raw
    },
  );

  testWidgets('[T2621] an open sheet shows the title the save answered with', (
    tester,
  ) async {
    const source =
        'Fix ![](https://kuhy-cloud.duckdns.org/todo-images/f1/1.jpg)';
    final relay = await _sheet(
      tester,
      parts: [
        {..._part('aaaa1111-0', 'Fix', _open), 'title_source': source},
      ],
    );
    relay.outcomes['task_part_edit'] = const RelayOk({
      'ok': true,
      'task': {
        'parts': [
          {
            'id': 'aaaa1111-0',
            'title': 'Fix more',
            'title_source': '$source more',
          },
        ],
      },
    });
    await tester.tap(_key('part-edit-aaaa1111-0'));
    await tester.pumpAndSettle();
    await tester.enterText(_key('part-title-aaaa1111-0'), '$source more');
    await tester.tap(_key('part-save-aaaa1111-0'));
    await tester.pumpAndSettle(); // the sheet's own card stays the old one
    expect(_name(tester, 'aaaa1111-0'), 'Fix more'); // live: image markdown
    expect(find.bySemanticsLabel('Edit Fix more'), findsOneWidget);
    await tester.tap(_key('part-edit-aaaa1111-0'));
    await tester.pumpAndSettle();
    final title = tester.widget<TextField>(_key('part-title-aaaa1111-0'));
    expect(title.controller!.text, '$source more'); // never drops the image
  });
}
