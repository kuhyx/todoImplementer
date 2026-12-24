// How often a published node is read while its counter keeps moving.
import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:todo_implementer/sync/pace.dart';

const _gap = Duration(seconds: 3);
const _second = Duration(seconds: 1);

void main() {
  testWidgets('the first read at once, then one per gap', (tester) async {
    final moves = StreamController<int>.broadcast();
    final got = <int?>[];
    final sub = Pace(_gap).reads(moves.stream).listen(got.add);
    await tester.pump();
    expect(got, [null]);
    for (var rev = 1; rev <= 6; rev++) {
      moves.add(rev);
      await tester.pump(_second);
    }
    expect(got, [null, 3, 6]);
    // Nothing moved in this gap: the next move is read at once.
    await tester.pump(_gap);
    moves.add(7);
    await tester.pump();
    expect(got, [null, 3, 6, 7]);
    unawaited(sub.cancel());
  });

  testWidgets('moves during a slow read become one read', (tester) async {
    final moves = StreamController<int>.broadcast();
    final got = <int?>[];
    final reading = Completer<void>();
    unawaited(() async {
      await for (final rev in Pace(_gap).reads(moves.stream)) {
        got.add(rev);
        if (rev == null) await reading.future;
      }
    }());
    await tester.pump();
    moves
      ..add(1)
      ..add(2);
    await tester.pump(_gap * 2);
    expect(got, [null]);
    reading.complete();
    await tester.pump();
    expect(got, [null, 2]);
    await tester.pump(_gap);
    unawaited(moves.close());
    await tester.pump();
  });

  testWidgets('hurry ends the gap', (tester) async {
    final moves = StreamController<int>.broadcast();
    final got = <int?>[];
    final pace = Pace(_gap);
    final sub = pace.reads(moves.stream).listen(got.add);
    await tester.pump();
    moves.add(1);
    await tester.pump();
    expect(got, [null]);
    pace.hurry();
    await tester.pump();
    expect(got, [null, 1]);
    unawaited(sub.cancel());
  });
}
