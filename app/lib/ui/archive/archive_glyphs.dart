/// Glyphs and tones of the Notes page.
library;

import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/ui/archive/archive_spoken.dart';
import 'package:todo_implementer/ui/shade.dart';

/// Glyph of a note's status.
IconData noteIcon(String status) => switch (status) {
  'in progress' => Icons.autorenew,
  'done' => Icons.check_circle_outline,
  'abandoned' => Icons.block,
  _ => Icons.radio_button_unchecked,
};

/// Tone of a note's status: what is still open stands out.
Tone noteTone(String status) => switch (status) {
  'todo' => Tone.warning,
  'in progress' => Tone.info,
  _ => Tone.muted,
};

/// An icon button of the page, [id] in its key and its spoken name.
Widget archiveButton(
  String id,
  IconData icon,
  VoidCallback? onTap, {
  bool on = false,
}) => Semantics(
  label: spoken[id],
  button: true,
  excludeSemantics: true,
  child: Builder(
    builder: (context) => IconButton(
      key: Key('archive-$id'),
      onPressed: onTap,
      icon: Icon(icon, color: context.maybeTone(on ? Tone.accent : null)),
    ),
  ),
);
