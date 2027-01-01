import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:todo_implementer/shell/night_lock.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/sessions_feed.dart';
import 'package:todo_implementer/sync/step_times.dart';
import 'package:todo_implementer/ui/board/new_task_draft.dart';

/// Every test runs at noon: the night lock never hides the app under test.
/// Each test gets an empty add-task draft (T2493): no draft leaks from the
/// test before it, and none reaches the device's preferences.
/// The step lengths that a started app keeps are forgotten too: the whole suite
/// runs in one process, so the next test's log would show them.
Future<void> testExecutable(FutureOr<void> Function() testMain) async {
  nightClock = () => DateTime(2026, 11, 21, 12);
  setUp(() {
    StepTimes.here = null;
    keptSent.clear();
    LoadTrack.onEnd = null;
    newTaskDrafts = MemoryNewTaskDrafts();
    final kept = <String, NewTaskDrafts>{};
    messageDrafts = (id) => kept.putIfAbsent(id, MemoryNewTaskDrafts.new);
  });
  await testMain();
}
