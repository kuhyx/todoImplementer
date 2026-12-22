import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/track/track_page.dart';

import '../support/fakes.dart';

void main() {
  final sample = jsonDecode(
    File('../tests/fixtures/track.json').readAsStringSync(),
  ) as Json;

  Future<FakeRelay> open(WidgetTester tester, RelayOutcome first) async {
    final relay = FakeRelay()..outcomes['umbrella'] = first;
    await tester.pumpWidget(
      MaterialApp(
        home: TrackPage(relay: relay, card: '2d0704cd-0'),
      ),
    );
    await tester.pump();
    return relay;
  }

  testWidgets('shows the run and reads it again every 5 s', (tester) async {
    tester.view.physicalSize = const Size(1200, 4000);
    addTearDown(tester.view.reset);
    final relay = await open(tester, RelayOk(sample));
    expect(relay.sent.single.$2, {'card': '2d0704cd-0'});
    expect(find.text(str(sample, 'title')), findsOneWidget);
    for (final kid in objs(sample, 'kids')) {
      expect(find.byKey(Key('kid-${str(kid, 'id')}')), findsOneWidget);
    }
    await tester.pump(kTrackPoll);
    expect(relay.sent, hasLength(2));
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('a child shows its last issue; its log opens', (tester) async {
    tester.view.physicalSize = const Size(1200, 4000);
    addTearDown(tester.view.reset);
    final relay = await open(tester, RelayOk(sample));
    relay.outcomes['umbrella_log'] = const RelayOk({'text': 'line one'});
    final kid = objs(sample, 'kids').firstWhere((k) => k['last_issue'] != null);
    final id = str(kid, 'id');
    await tester.tap(find.text(str(kid, 'repo')));
    await tester.pump();
    expect(find.byKey(Key('kid-detail-$id')), findsOneWidget);
    final logged = objs(sample, 'kids').firstWhere((k) => flag(k, 'log'));
    await tester.tap(find.byKey(Key('log-${str(logged, 'id')}')));
    await tester.pump();
    await tester.pump(const Duration(seconds: 1));
    expect(find.text('line one'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('a failed read shows its glyph', (tester) async {
    await open(tester, const RelayFailed(code: 'not_found', error: 'no run'));
    expect(find.byKey(const Key('track-failed')), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('an umbrella card counts its children and opens the view', (
    tester,
  ) async {
    pixel6a(tester);
    final relay = FakeRelay()..outcomes['umbrella'] = RelayOk(sample);
    final c = {
      ...card('c1'),
      'umbrella': {'done': 2, 'total': 7},
    };
    relay.outcomes['task_detail'] = RelayOk({'card': c, 'body': 'the note'});
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: BoardPage(relay: relay)),
      ),
    );
    relay.push(boardJson([c]));
    await tester.pumpAndSettle();
    expect(find.text('2/7'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('card-c1')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('sheet-track')));
    await tester.pump();
    await tester.pump(const Duration(seconds: 1));
    expect(find.byType(TrackPage), findsOneWidget);
    expect(relay.acts.last.$2, {'card': 'c1'});
    await tester.pumpWidget(const SizedBox());
  });
}
