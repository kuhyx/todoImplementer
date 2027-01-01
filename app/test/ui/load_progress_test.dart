import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/ui/load_log.dart';
import 'package:todo_implementer/ui/load_progress.dart';

void main() {
  testWidgets('shows the bar, the step, how many and the time', (tester) async {
    var now = DateTime(2026, 12, 24);
    final load = LoadSteps(clock: () => now);
    final track = load.track(Steps.phoneRequest);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: Center(child: LoadProgress(load))),
      ),
    );
    expect(find.text('1/6'), findsOneWidget);
    now = now.add(const Duration(seconds: 5));
    track.at(LoadStep.claim);
    now = now.add(const Duration(seconds: 60));
    await tester.pump(const Duration(seconds: 1));
    expect(find.text('4/6'), findsOneWidget);
    expect(find.text('queued'), findsOneWidget);
    expect(find.text('1 min 5 s'), findsOneWidget);
    expect(find.text('1 min 0 s'), findsOneWidget); // the step's own
    final bar = tester.widget<LinearProgressIndicator>(
      find.byType(LinearProgressIndicator),
    );
    expect(bar.value, 0.5);
  });

  testWidgets('a tap opens the live log; a slow step offers Retry and Cancel', (
    tester,
  ) async {
    var now = DateTime(2026, 12, 29);
    final load = LoadSteps(clock: () => now);
    final track = load.track(Steps.phoneRequest);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: Center(child: LoadProgress(load))),
      ),
    );
    now = now.add(const Duration(milliseconds: 200));
    track
      ..at(LoadStep.write)
      ..sending(SendPhase.reply);
    final taps = <String>[];
    track
      ..retry = (() => taps.add('retry'))
      ..cancel = (() => taps.add('cancel'));
    now = now.add(const Duration(seconds: 4));
    await tester.pump(const Duration(seconds: 1));
    expect(find.text('Retry'), findsNothing);
    now = now.add(const Duration(seconds: 3));
    await tester.pump(const Duration(seconds: 1));
    expect(find.text('7 s'), findsNWidgets(2)); // the wait's and the step's
    await tester.tap(find.text('Retry'));
    await tester.tap(find.text('Cancel'));
    expect(taps, ['retry', 'cancel']);

    const words = 'awaiting';
    await tester.tap(find.text(words));
    await tester.pumpAndSettle(const Duration(milliseconds: 100));
    final log = find.byType(LoadLog);
    Finder row(String text) =>
        find.descendant(of: log, matching: find.text(text));
    expect(row('encrypting'), findsOneWidget);
    expect(row('0.2 s'), findsOneWidget);
    expect(row(words), findsOneWidget);
    expect(row('7.0 s'), findsOneWidget);
    expect(row('Retry'), findsOneWidget);
    load.finish();
    await tester.pump(); // it is told in a microtask
    await tester.pump();
    expect(row('Retry'), findsNothing);
  });

  test('no page draws a loader of its own', () {
    // usage_gauges.dart draws a gauge: how much of the plan is used.
    // chart_view.dart ranks shares of the largest value, not a load.
    // step_line.dart shows how far a session's plan is, not a load.
    const allowed = {
      'load_progress.dart',
      'usage_gauges.dart',
      'chart_view.dart',
      'step_line.dart',
    };
    final bare = [
      for (final f in Directory('lib').listSync(recursive: true))
        if (f is File &&
            f.path.endsWith('.dart') &&
            !allowed.contains(f.uri.pathSegments.last) &&
            f.readAsStringSync().contains('ProgressIndicator('))
          f.path,
    ];
    expect(bare, isEmpty);
  });
}
