/// One order in a sort picker: its glyph and one word for it (kuhy,
/// 2026-12-24: "add a one word expanation to shoe sorting options").
library;

import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/ui/shade.dart';

/// A glyph and its word.
class SortRow extends StatelessWidget {
  /// Creates the row; [picked] marks the order in use.
  const new({
    required this.icon,
    required this.word,
    this.picked = false,
    super.key,
  });

  /// The order's glyph.
  final IconData icon;

  /// What it sorts by, in one word.
  final String word;

  /// Whether this order is the one in use.
  final bool picked;

  @override
  Widget build(BuildContext context) {
    // Read here, not by the opener: an open menu follows a theme change.
    final color = picked ? context.tone(Tone.accent) : null;
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(icon, color: color),
        const SizedBox(width: 12),
        Flexible(
          child: Text(
            word,
            style: color == null ? null : TextStyle(color: color),
          ),
        ),
      ],
    );
  }
}
