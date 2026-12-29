/// What the card sheet's actions are called on the relay, and which of them
/// have a place of their own in the sheet (`card_sheet.dart`).
library;

import 'package:todo_implementer/model/board.dart';

/// Relay kind of a card action id (`spec-ok` -> `task_spec_ok`).
String kindOf(String actionId) => 'task_${actionId.replaceAll('-', '_')}';

/// The `task_detail` wait (T2314): a dead worker shows the failure glyph.
const kDetailPatience = Duration(seconds: 15);

/// Actions drawn in their own place (the message box's send, the pickers)
/// or not at all (`open` is a window on the PC: no relay kind; the spec
/// answers form went with the old drawer, as on the web; `done-when` is
/// its own field; the file's two are `file_buttons.dart`).
const kPlaced = {
  'model',
  'effort',
  'priority',
  'open',
  'open-file',
  'open-folder',
  'send',
  'spec-answers',
  'done-when',
  'allow',
  'deny',
};

/// The panel's buttons that answer a need; stop, done and copy do not.
const _kAnswers = {
  'start',
  'go',
  'copy-fix',
  'rerun',
  'spec-ok',
  'lesson-approve',
};

/// The buttons in [card]'s panel that answer what it needs kuhy for: the dot
/// leads to them, and without one there is no dot (kuhy, 2026-12-25).
Set<String> answersOf(TaskCard card) => {
  if (card.needs != null)
    for (final a in card.actions)
      if (a.enabled && _kAnswers.contains(a.id)) a.id,
};

/// Why the dot shows, for the screen reader; empty for no dot.
String alertOf(TaskCard card) =>
    answersOf(card).isEmpty ? '' : card.needs?.text ?? '';
