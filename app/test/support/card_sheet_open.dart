/// Opens a card's sheet from the board, for the card sheet tests.
library;

import 'package:design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/board_page.dart';

import 'fakes.dart';

/// Expects [got] to be a call of [kind] with [body].
void expectSent((String, Json) got, String kind, Json body) {
  expect(got.$1, kind);
  expect(got.$2, body);
}

/// Why a card needs him, in [category].
Json needsJson(String category, {String? command}) => {
  'kind': 'spec_questions',
  'text': 'needs it',
  'category': category,
  'effort': 1,
  'command': ?command,
};

/// Pumps a board with one card [c] in Needs you and opens its sheet; the
/// sheet reads [detail] (an empty answer by default).
Future<FakeRelay> openCardSheet(
  WidgetTester tester,
  Json c, {
  Json? detail,
}) async {
  pixel6a(tester);
  final relay = FakeRelay();
  if (detail != null) relay.outcomes['task_detail'] = RelayOk(detail);
  await tester.pumpWidget(
    MaterialApp(
      theme: buildDarkTheme(),
      home: Scaffold(body: BoardPage(relay: relay)),
    ),
  );
  relay.push(boardJson([c]));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(ValueKey('card-${c['id']}')));
  await tester.pumpAndSettle();
  return relay;
}

/// A Needs you card that offers [actions].
Json needsCard(List<Json> actions, {Json? needs}) => card(
  'c1',
  column: 'needs_you',
  status: 'needs_you',
  needs: needs ?? needsJson('action'),
  actions: actions,
);
