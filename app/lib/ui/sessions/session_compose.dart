/// The prompt box under a session's transcript, one row (kuhy, 2026-12-22):
/// the notes' image strip around the text field, then send, or stop while a
/// phone or page turn runs, and what the sheet puts after it. Send is live only
/// when the server says so (`send_ok`); a tap on the disabled one shows the
/// server's reason (`send_reason`) in a tooltip.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/sessions.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/ui/board/glyphs.dart' show tapTip;
import 'package:todo_implementer/ui/board/image_attach.dart';
import 'package:todo_implementer/ui/board/image_strip.dart';
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/sessions/session_glyphs.dart';
import 'package:todo_implementer/ui/shade.dart';

/// The read-only chip of [model] (no picker: a send runs on it).
Widget modelChip(String model) => Semantics(
  label: '${spoken['model']}: ${modelLabel(model)}',
  excludeSemantics: true,
  child: Row(
    key: const Key('session-model'),
    mainAxisSize: MainAxisSize.min,
    spacing: AppSpacing.xs,
    children: [
      const Icon(Icons.psychology_outlined, size: 16),
      Flexible(child: Text(modelLabel(model))),
    ],
  ),
);

/// Prompt box, image strip and send or stop for [session].
class SessionCompose extends StatelessWidget {
  /// Creates the box.
  const new({
    required this.session,
    required this.text,
    required this.images,
    required this.load,
    required this.onSend,
    required this.onStop,
    this.sent = false,
    this.tail = const [],
    super.key,
  });

  /// The session as the server lists it now.
  final Session session;

  /// The prompt.
  final TextEditingController text;

  /// Its images.
  final ImageAttach images;

  /// The send or stop on its way, null when none is.
  final LoadSteps? load;

  /// A send or stop is on its way.
  bool get busy => load != null;

  /// A send went out and the list has not caught up yet: send stays off.
  final bool sent;

  /// What ends the row after send (the outcome glyph, the more button).
  final List<Widget> tail;

  /// Sends the prompt.
  final VoidCallback onSend;

  /// Stops the running turn.
  final VoidCallback onStop;

  Widget _icon(IconData still) => switch (load) {
    final load? => LoadMark(load),
    null => Icon(still),
  };

  Widget _trailing() {
    final s = session;
    if (s.stopOk) {
      return Semantics(
        label: spoken['stop'],
        button: true,
        excludeSemantics: true,
        child: Builder(
          builder: (context) => IconButton(
            key: const Key('session-stop'),
            tooltip: sessionTooltip('stop'),
            color: context.tone(Tone.danger),
            onPressed: busy ? null : onStop,
            icon: _icon(Icons.stop),
          ),
        ),
      );
    }
    final live = s.sendOk && !busy && !sent;
    final button = IconButton.filled(
      key: const Key('session-send'),
      tooltip: live ? sessionTooltip('send') : null,
      onPressed: live ? onSend : null,
      icon: _icon(Icons.send),
    );
    final reason = s.sendOk ? '' : s.sendReason;
    return Semantics(
      label: reason.isEmpty ? spoken['send'] : '${spoken['send']}: $reason',
      button: true,
      enabled: live,
      excludeSemantics: true,
      child: reason.isEmpty
          ? button
          : tapTip(reason, key: const Key('session-send-reason'), button),
    );
  }

  @override
  Widget build(BuildContext context) => ImageStrip(
    attach: images,
    prefix: 'session',
    onSend: session.sendOk && !busy && !sent ? onSend : null,
    field: TextField(
      key: const Key('session-text'),
      controller: text,
      contentInsertionConfiguration: images.paste,
      minLines: 1,
      maxLines: 5,
    ),
    trailing: Row(
      mainAxisSize: MainAxisSize.min,
      children: [_trailing(), ...tail],
    ),
  );
}
