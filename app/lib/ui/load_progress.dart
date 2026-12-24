/// How far a wait is: a bar, the step that runs, how many there are and the
/// time so far. The one loader of the app: no page draws a bare spinner
/// (`test/ui/load_progress_test.dart` holds that).
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/sync/load_steps.dart';

/// Rebuilds with every step of [steps] and once a second for the time.
class _Follow extends StatefulWidget {
  const new({required this.steps, required this.builder});

  final LoadSteps steps;
  final WidgetBuilder builder;

  @override
  State<_Follow> createState() => _FollowState();
}

class _FollowState extends State<_Follow> {
  late final Timer _tick;

  void _redraw() => setState(() {});

  @override
  void initState() {
    super.initState();
    widget.steps.addListener(_redraw);
    _tick = Timer.periodic(const Duration(seconds: 1), (_) => _redraw());
  }

  @override
  void didUpdateWidget(_Follow old) {
    super.didUpdateWidget(old);
    if (identical(old.steps, widget.steps)) return;
    old.steps.removeListener(_redraw);
    widget.steps.addListener(_redraw);
  }

  @override
  void dispose() {
    widget.steps.removeListener(_redraw);
    _tick.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.builder(context);
}

/// [elapsed] as the user reads it: `7 s`, `2 min 5 s`.
String loadTime(Duration elapsed) {
  final s = elapsed.inSeconds < 0 ? 0 : elapsed.inSeconds;
  return s < 60 ? '$s s' : '${s ~/ 60} min ${s % 60} s';
}

/// The loader of a page, a sheet or a list.
class LoadProgress extends StatelessWidget {
  /// Creates the loader of [steps]; [what] names what is loaded.
  const new(this.steps, {this.what, super.key});

  /// The wait it shows.
  final LoadSteps steps;

  /// What is loaded, for the screen reader ("the transcript").
  final String? what;

  /// The widest it gets: a bar over a whole PC window reads as a border.
  static const double maxWidth = 360;

  @override
  Widget build(BuildContext context) => _Follow(
    steps: steps,
    builder: (context) {
      final theme = Theme.of(context);
      final small = theme.textTheme.bodySmall;
      final count = 'Step ${steps.number} of ${steps.total}';
      final time = loadTime(steps.elapsed);
      return Semantics(
        label: ['Loading', ?what].join(' '),
        value: '$count, ${steps.words}, $time',
        excludeSemantics: true,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: maxWidth),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: AppSpacing.xs,
            children: [
              Row(
                spacing: AppSpacing.sm,
                children: [
                  Expanded(
                    child: Text(
                      count,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: small,
                    ),
                  ),
                  Text(time, maxLines: 1, style: small),
                ],
              ),
              LinearProgressIndicator(value: steps.value),
              Text(
                steps.words,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: small,
              ),
            ],
          ),
        ),
      );
    },
  );
}

/// The same in a button or a thumbnail, where no words fit: how much is done,
/// as a ring around the step's number.
class LoadRing extends StatelessWidget {
  /// Creates the ring of [steps].
  const new(this.steps, {this.size = 20, super.key});

  /// The wait it shows.
  final LoadSteps steps;

  /// Its width and height.
  final double size;

  @override
  Widget build(BuildContext context) => _Follow(
    steps: steps,
    builder: (context) => Semantics(
      label: 'Loading',
      value: 'Step ${steps.number} of ${steps.total}, ${steps.words}',
      excludeSemantics: true,
      child: SizedBox.square(
        dimension: size,
        child: Stack(
          fit: StackFit.expand,
          alignment: Alignment.center,
          children: [
            CircularProgressIndicator(value: steps.value, strokeWidth: 2),
            Center(
              child: Text(
                '${steps.number}',
                textScaler: TextScaler.noScaling,
                style: Theme.of(context).textTheme.labelSmall
                    ?.copyWith(fontSize: size / 2, height: 1),
              ),
            ),
          ],
        ),
      ),
    ),
  );
}
