/// How long ago a tile last changed, in the badge row beside its terminal
/// glyph: 5m, 3h, 12d.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/sessions_view.dart';
import 'package:todo_implementer/ui/shade.dart';

/// The time since [updated] (epoch s); nothing when it is null. The board
/// page draws its tiles again each minute.
class TileAge extends StatelessWidget {
  /// Creates the label.
  const new(this.updated, {super.key});

  /// The last change.
  final int? updated;

  @override
  Widget build(BuildContext context) {
    final at = updated;
    if (at == null) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(right: AppSpacing.xs),
      child: Text(
        ageOf(DateTime.fromMillisecondsSinceEpoch(at * 1000), DateTime.now()),
        style: TextStyle(
          color: context.shade(AppPalette.mutedOnDark),
          fontSize: AppTextSize.caption,
        ),
      ),
    );
  }
}
