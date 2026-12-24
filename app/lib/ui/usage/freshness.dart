/// Says how current the statistics on screen are, without taking room from
/// them: a thin bar while reading, the age of an old copy, a failed refresh.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/usage/format.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/ui/load_progress.dart';

/// An answer older than this shows its age.
const kShownOld = Duration(seconds: 120);

/// Content older than this is read again when its tab comes back.
const kShownFresh = Duration(seconds: 60);

/// When an answer the PC is rebuilding is asked for again.
const kAskAgain = Duration(seconds: 8);

/// [child] with the freshness marks laid over its edges.
class Freshness extends StatelessWidget {
  /// Creates the marks.
  const new({
    required this.child,
    required this.load,
    required this.kept,
    required this.asOf,
    required this.error,
    required this.retry,
    super.key,
  });

  /// The content.
  final Widget child;

  /// The answer on its way, null when none is.
  final LoadSteps? load;

  /// Whether the content is the copy kept on this device.
  final bool kept;

  /// When the content was built, epoch seconds.
  final double? asOf;

  /// Why the content on screen could not be refreshed, or null.
  final Object? error;

  /// Reads again.
  final VoidCallback retry;

  @override
  Widget build(BuildContext context) {
    final at = asOf;
    final age = at == null
        ? null
        : DateTime.now().millisecondsSinceEpoch / 1000 - at;
    final old = kept || (age != null && age > kShownOld.inSeconds);
    return Stack(
      fit: StackFit.expand,
      children: [
        child,
        if (load case final load?)
          Positioned(
            top: 0,
            left: 0,
            right: 0,
            child: ColoredBox(
              color: Theme.of(context).scaffoldBackgroundColor,
              child: Center(
                child: LoadProgress(
                  load,
                  key: const ValueKey('usage-refreshing'),
                  what: 'newer numbers',
                ),
              ),
            ),
          ),
        if (old || error != null)
          Positioned(
            right: 0,
            bottom: 0,
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (old) ...[
                  const Icon(Icons.history, size: 16, semanticLabel: 'Age'),
                  if (age != null) Text(duration(age < 0 ? 0 : age.round())),
                ],
                if (error case final e?)
                  IconButton(
                    key: const ValueKey('usage-refresh-failed'),
                    tooltip: 'retry',
                    visualDensity: VisualDensity.compact,
                    icon: Icon(
                      Icons.sync_problem,
                      color: AppPalette.danger,
                      semanticLabel: '$e',
                    ),
                    onPressed: retry,
                  ),
              ],
            ),
          ),
      ],
    );
  }
}
