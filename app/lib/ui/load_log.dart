/// The live log of a wait: each step of each request, how long it took, how
/// long it takes as a rule, and Retry and Cancel for one that hangs (kuhy,
/// 2026-12-29: 7fedabfb-4).
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/step_times.dart';

/// [d] to a tenth of a second.
String stepTime(Duration d) =>
    '${(d.inMilliseconds / 1000).toStringAsFixed(1)} s';

/// Whether the running step of [steps] takes much longer than usual.
bool runsSlow(LoadSteps steps) {
  final track = steps.running;
  final step = track?.step;
  if (track == null || step == null) return false;
  return StepTimes.here?.isSlow(step, track.stepElapsed) ??
      track.stepElapsed > StepTimes.leastSlow;
}

/// Retry and Cancel of the request that runs; nothing when it has none.
class LoadButtons extends StatelessWidget {
  /// Creates the buttons for [track].
  const new(this.track, {super.key});

  /// The request.
  final LoadTrack track;

  @override
  Widget build(BuildContext context) => Row(
    mainAxisAlignment: MainAxisAlignment.end,
    children: [
      if (track.cancel case final cancel?)
        TextButton(
          key: const ValueKey('load-cancel'),
          onPressed: cancel,
          child: const Text('Cancel'),
        ),
      if (track.retry case final retry?)
        TextButton(
          key: const ValueKey('load-retry'),
          onPressed: retry,
          child: const Text('Retry'),
        ),
    ],
  );
}

/// The rows of the log; drawn again by the one who follows [steps].
class LoadLog extends StatelessWidget {
  /// Creates the log of [steps].
  const new(this.steps, {super.key});

  /// The wait.
  final LoadSteps steps;

  @override
  Widget build(BuildContext context) {
    final running = steps.running;
    return ListView(
      shrinkWrap: true,
      padding: const EdgeInsets.all(AppSpacing.md),
      children: [
        for (final track in steps.tracks)
          for (final step in track.steps)
            if (track.lengths[step] ??
                    (identical(track, running) && track.step == step
                        ? track.stepElapsed
                        : null)
                case final length?)
              _row(context, track, step, length),
        if (running != null) LoadButtons(running),
      ],
    );
  }

  Widget _row(
    BuildContext context,
    LoadTrack track,
    LoadStep step,
    Duration length,
  ) {
    final usual = StepTimes.here?.usual(step);
    final runs = track.step == step;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
      child: Row(
        spacing: AppSpacing.sm,
        children: [
          Icon(runs ? Icons.more_horiz : Icons.check, size: 16),
          Expanded(
            child: Text([step.words, if (runs) ?track.phase?.words].join(': ')),
          ),
          Text(
            [
              stepTime(length),
              if (usual != null) 'usually ${stepTime(usual)}',
            ].join(', '),
          ),
        ],
      ),
    );
  }
}
