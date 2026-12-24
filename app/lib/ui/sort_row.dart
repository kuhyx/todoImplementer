/// One order in a sort picker: its glyph and one word for it (kuhy,
/// 2026-12-24: "add a one word expanation to shoe sorting options").
library;

import 'package:material_ui/material_ui.dart';

/// A glyph and its word.
class SortRow extends StatelessWidget {
  /// Creates the row; [color] marks the picked order.
  const new({required this.icon, required this.word, this.color, super.key});

  /// The order's glyph.
  final IconData icon;

  /// What it sorts by, in one word.
  final String word;

  /// Colour of both, null for the menu's own.
  final Color? color;

  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      Icon(icon, color: color),
      const SizedBox(width: 12),
      Text(word, style: color == null ? null : TextStyle(color: color)),
    ],
  );
}
