/// The one-tap board row of the PC page while the browser was not asked
/// yet whether it may show notifications: only a tap may ask. Allowed or
/// blocked, it is gone, until the browser fails to draw one.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/notify/desk_notes.dart';

/// The row's text.
const kNotesAskText = 'Notifications?';

/// The row's text when the browser could not draw a notification.
const kNotesUndrawnText = 'about:config → alerts.useSystemBackend=false';

/// The row for [notes].
class NotesAsk extends StatelessWidget {
  /// Creates the row.
  const new({required this.notes, super.key});

  /// What the tap turns on.
  final DeskNotes notes;

  @override
  Widget build(BuildContext context) => ValueListenableBuilder<DeskHint?>(
    valueListenable: notes.hint,
    builder: (context, hint, _) => switch (hint) {
      null => const SizedBox.shrink(),
      DeskHint.ask => AppCard(
        key: const Key('notes-banner'),
        padding: EdgeInsets.zero,
        child: ListTile(
          leading: const Icon(Icons.notifications_none),
          title: const Text(kNotesAskText),
          trailing: IconButton(
            key: const Key('notes-allow'),
            tooltip: 'allow',
            icon: const Icon(Icons.chevron_right),
            onPressed: () => unawaited(notes.ask()),
          ),
        ),
      ),
      DeskHint.undrawn => AppCard(
        key: const Key('notes-undrawn'),
        padding: EdgeInsets.zero,
        child: ListTile(
          leading: Icon(
            Icons.notifications_off_outlined,
            color: context.statusColors.warning,
          ),
          title: const Text(kNotesUndrawnText),
        ),
      ),
    },
  );
}
