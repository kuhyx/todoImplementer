import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/sync/load_steps.dart';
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
    expect(find.text('Step 1 of 6'), findsOneWidget);
    track.at(LoadStep.claim);
    now = now.add(const Duration(seconds: 65));
    await tester.pump(const Duration(seconds: 1));
    expect(find.text('Step 4 of 6'), findsOneWidget);
    expect(find.text('Waiting for the PC to take it'), findsOneWidget);
    expect(find.text('1 min 5 s'), findsOneWidget);
    final bar = tester.widget<LinearProgressIndicator>(
      find.byType(LinearProgressIndicator),
    );
    expect(bar.value, 0.5);
  });

  test('no page draws a loader of its own', () {
    // usage_gauges.dart draws a gauge: how much of the plan is used.
    // chart_view.dart ranks shares of the largest value, not a load.
    const allowed = {
      'load_progress.dart',
      'usage_gauges.dart',
      'chart_view.dart',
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
