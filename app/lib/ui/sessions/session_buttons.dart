/// The session page's icon buttons, shared by the sheet and the bulk bar:
/// names are screen-reader text only (textgate).
library;

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/ui/sessions/session_glyphs.dart';
import 'package:todo_implementer/ui/shade.dart';

/// Windows at least this wide are a desktop: resume is offered.
const desktopWidth = 600.0;

/// An icon button whose name is screen-reader text only (textgate).
Widget sessionButton(
  String id,
  IconData icon,
  VoidCallback? onPressed, {
  VoidCallback? onLongPress,
  Tone? color,
  String? label,
}) => Semantics(
  label: label ?? spoken[id],
  button: true,
  excludeSemantics: true,
  child: Builder(
    builder: (context) => IconButton(
      key: Key('session-$id'),
      color: context.maybeTone(color),
      onPressed: onPressed,
      onLongPress: onLongPress,
      tooltip: sessionTooltip(id),
      icon: Icon(icon),
    ),
  ),
);

/// Move to the board: live only when the server said it can succeed; a
/// blocked one is disabled and its label is the server's reason.
Widget handoffButton({
  required bool live,
  required String? blocked,
  required VoidCallback onRun,
  String id = 'handoff',
}) => sessionButton(
  id,
  Icons.smart_toy_outlined,
  live && blocked == null ? onRun : null,
  label: (blocked?.isEmpty ?? true) ? null : blocked,
);

/// The hold-to-confirm delete button.
Widget deleteButton({required bool live, required VoidCallback onConfirm}) =>
    sessionButton(
      'delete',
      Icons.delete_outline,
      live ? HapticFeedback.heavyImpact : null,
      onLongPress: live ? onConfirm : null,
      color: Tone.danger,
    );
