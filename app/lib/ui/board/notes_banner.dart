/// The one-tap board banner of the PC page while the browser was not asked
/// yet whether it may show notifications: only a tap may ask. Allowed or
/// blocked, it is gone, until the browser fails to draw one.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/notify/desk_notes.dart';

/// The banner's text.
const kNotesBannerText = 'Get a notification when a card needs you or is done';

/// The banner's text when the browser could not draw a notification.
const kNotesUndrawnText =
    'This browser cannot draw notifications here. In about:config set '
    'alerts.useSystemBackend to false';

/// The banner for [notes].
class NotesBanner extends StatelessWidget {
  /// Creates the banner.
  const new({required this.notes, super.key});

  /// What the tap turns on.
  final DeskNotes notes;

  @override
  Widget build(BuildContext context) => ValueListenableBuilder<DeskHint?>(
    valueListenable: notes.hint,
    builder: (context, hint, _) => switch (hint) {
      null => const SizedBox.shrink(),
      DeskHint.ask => AppBanner(
        kNotesBannerText,
        key: const Key('notes-banner'),
        icon: Icons.notifications_none,
        action: IconButton(
          key: const Key('notes-allow'),
          tooltip: 'allow',
          icon: const Icon(Icons.chevron_right),
          onPressed: () => unawaited(notes.ask()),
        ),
      ),
      DeskHint.undrawn => const AppBanner(
        kNotesUndrawnText,
        key: Key('notes-undrawn'),
        tone: AppPillTone.warning,
        icon: Icons.notifications_off_outlined,
      ),
    },
  );
}
