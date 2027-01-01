/// The step a running card is on (d169c86d-0): `3/7 running tests` over a
/// thin bar; its session's last action, with no bar, before it has a plan.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/card_parts.dart';
import 'package:todo_implementer/ui/shade.dart';

/// One line of a tile, and its bar.
class StepLine extends StatelessWidget {
  /// Creates the line.
  const new(this.step, {super.key});

  /// What the card does now.
  final CardStep step;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: AppSpacing.xs),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          stepWords(step),
          key: const Key('card-step'),
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(
            color: context.shade(AppPalette.textOnDark),
            fontSize: AppTextSize.caption,
          ),
        ),
        if (step case (:final n?, :final of?, text: _))
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: LinearProgressIndicator(value: n / of),
          ),
      ],
    ),
  );
}

/// Fills the middle of a tile's bottom row: with the repo, when a [StepLine]
/// has taken its line.
class TileRepo extends StatelessWidget {
  /// Creates the filler; [repo] can be empty.
  const new(this.repo, {super.key});

  /// The repo's short name.
  final String repo;

  @override
  Widget build(BuildContext context) => Expanded(
    child: Padding(
      padding: const EdgeInsets.symmetric(horizontal: AppSpacing.xs),
      child: Text(
        repo,
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        style: TextStyle(
          color: context.shade(AppPalette.mutedOnDark),
          fontSize: AppTextSize.caption,
        ),
      ),
    ),
  );
}
