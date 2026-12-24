import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/usage/usage_page.dart';

import '../support/fakes.dart';
import '../support/usage_fakes.dart';

double _now() => DateTime.now().millisecondsSinceEpoch / 1000;

Json _data(Map<String, RelayOutcome> canned, String path) =>
    (canned[path]! as RelayOk).data;

Widget _app(FakeUsageRelay relay) => MaterialApp(
  theme: buildDarkTheme(),
  home: Scaffold(
    body: SafeArea(child: UsagePage(relay: relay)),
  ),
);

/// Frames without settling: a held answer keeps the progress bar running.
Future<void> _frames(WidgetTester tester) async {
  for (var i = 0; i < 4; i++) {
    await tester.pump(const Duration(milliseconds: 50));
  }
}

Future<void> _open(WidgetTester tester, FakeUsageRelay relay) async {
  pixel6a(tester);
  await tester.pumpWidget(_app(relay));
  await _frames(tester);
}

const _refreshing = ValueKey('usage-refreshing');

void main() {
  testWidgets('kept content is drawn before any answer arrives', (
    tester,
  ) async {
    final canned = cannedUsage();
    final relay = FakeUsageRelay()
      ..answers.addAll(canned)
      ..hold = Completer<void>()
      ..keptAnswers['/panel/overview'] = {
        ..._data(canned, '/panel/overview'),
        'as_of': _now() - 7200,
      };
    await _open(tester, relay);
    expect(find.text(r'$12.50'), findsOneWidget);
    // The only wait on the page is the refresh of what it already shows.
    expect(find.byType(LoadProgress), findsOneWidget);
    expect(find.byKey(_refreshing), findsOneWidget);
    expect(find.bySemanticsLabel('Age'), findsOneWidget);
    relay.hold!.complete();
    await tester.pumpAndSettle();
    expect(find.byKey(_refreshing), findsNothing);
    expect(find.bySemanticsLabel('Age'), findsNothing);
  });

  testWidgets('with nothing kept the 50 row answer shows first', (
    tester,
  ) async {
    final canned = cannedUsage();
    final rows = _data(canned, '/panel/sessions')['sessions'] as List;
    final relay = FakeUsageRelay()..answers.addAll(canned);
    await _open(tester, relay);
    await tester.pumpAndSettle();
    relay
      ..answers['/panel/sessions'] = RelayOk({
        'sessions': rows,
        '_tables': {
          'sessions': {'matched': 900, 'shown': rows.length},
        },
      })
      ..asked.clear();
    // Let the first page through, then hold the full read.
    final first = Completer<void>();
    final full = Completer<void>();
    relay.hold = first;
    await tester.tap(find.byKey(const ValueKey('usage-tab-sessions')));
    await tester.pump();
    relay.hold = full;
    first.complete();
    await _frames(tester);
    expect(find.text('900'), findsOneWidget);
    expect(find.byKey(_refreshing), findsOneWidget);
    expect(relay.asked.map((a) => a.$2), [
      't.sessions.limit=50',
      't.sessions.limit=0',
    ]);
    relay.answers['/panel/sessions'] = RelayOk({'sessions': rows});
    full.complete();
    await tester.pumpAndSettle();
    expect(find.text('30'), findsOneWidget);
  });

  testWidgets('a failed refresh keeps the content and offers retry', (
    tester,
  ) async {
    final canned = cannedUsage();
    final relay = FakeUsageRelay()
      ..keptAnswers['/panel/overview'] = _data(canned, '/panel/overview');
    await _open(tester, relay);
    await tester.pumpAndSettle();
    expect(find.text(r'$12.50'), findsOneWidget);
    relay.answers.addAll(canned);
    await tester.tap(find.byKey(const ValueKey('usage-refresh-failed')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('usage-refresh-failed')), findsNothing);
  });

  testWidgets('a stale answer is asked for once more', (tester) async {
    final canned = cannedUsage();
    final relay = FakeUsageRelay()
      ..answers['/panel/overview'] = RelayOk({
        ..._data(canned, '/panel/overview'),
        'stale': true,
      });
    await _open(tester, relay);
    await tester.pumpAndSettle();
    expect(relay.asked, hasLength(1));
    await tester.pump(const Duration(seconds: 9));
    await tester.pumpAndSettle();
    await tester.pump(const Duration(seconds: 9));
    expect(relay.asked, hasLength(2));
  });

  testWidgets('autonomy draws the kept usage before the read', (tester) async {
    final relay = FakeUsageRelay()
      ..answers.addAll(cannedUsage())
      ..keptSnap = {
        'autonomy': {'cards': 4321},
      };
    await _open(tester, relay);
    await tester.pumpAndSettle();
    relay
      ..hold = Completer<void>()
      ..lastUsage = {
        'autonomy': {'cards': 5000},
      };
    await tester.tap(find.byKey(const ValueKey('usage-tab-autonomy')));
    await _frames(tester);
    expect(find.text('4.3k'), findsOneWidget);
    expect(find.byKey(_refreshing), findsOneWidget);
    relay.hold!.complete();
    await tester.pumpAndSettle();
    expect(find.text('5.0k'), findsOneWidget);
  });
}
