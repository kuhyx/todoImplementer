import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/step_times.dart';

void main() {
  test('keeps the last lengths of a step and knows a slow one', () async {
    SharedPreferences.setMockInitialValues({});
    final times = StepTimes(await SharedPreferences.getInstance());
    const step = LoadStep.write;
    bool slow(int seconds) => times.isSlow(step, Duration(seconds: seconds));
    expect(times.usual(step), isNull);
    expect((slow(5), slow(6)), (false, true));
    for (var s = 0; s <= StepTimes.kept; s++) {
      times.add(step, const Duration(seconds: 3));
    }
    times.add(step, const Duration(minutes: 1));
    expect(times.of(step), hasLength(StepTimes.kept));
    expect(times.of(step).last, const Duration(minutes: 1));
    expect(times.usual(step), const Duration(seconds: 3));
    expect((slow(9), slow(10)), (false, true));
    expect(times.usual(LoadStep.seal), isNull);
  });

  test('a track tells how long each step took', () {
    var now = DateTime(2026);
    final told = <(LoadStep, int)>[];
    LoadTrack.onEnd = (step, took) => told.add((step, took.inSeconds));
    addTearDown(() => LoadTrack.onEnd = null);
    final track = LoadSteps(clock: () => now).track(Steps.phoneRequest);
    now = now.add(const Duration(seconds: 1));
    track.at(LoadStep.write); // signIn was skipped
    now = now.add(const Duration(seconds: 4));
    expect(track.stepElapsed, const Duration(seconds: 4));
    track.done();
    expect(told, [(LoadStep.seal, 1), (LoadStep.write, 4)]);
  });
}
