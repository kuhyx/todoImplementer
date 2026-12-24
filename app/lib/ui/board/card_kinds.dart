/// What the card sheet's actions are called on the relay, and which of them
/// have a place of their own in the sheet (`card_sheet.dart`).
library;

/// Relay kind of a card action id (`spec-ok` -> `task_spec_ok`).
String kindOf(String actionId) => 'task_${actionId.replaceAll('-', '_')}';

/// The `task_detail` wait (T2314): a dead worker shows the failure glyph.
const kDetailPatience = Duration(seconds: 15);

/// Actions drawn in their own place (the message box's send, the pickers)
/// or not at all (`open` is a window on the PC: no relay kind; the spec
/// answers form went with the old drawer, as on the web; `done-when` is
/// its own field).
const kPlaced = {
  'model',
  'effort',
  'priority',
  'open',
  'send',
  'spec-answers',
  'done-when',
  'allow',
  'deny',
};
