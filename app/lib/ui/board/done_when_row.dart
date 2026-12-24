/// The card sheet's own field for "Done when" (`done-when` is a text, not a
/// click), with its send.
library;

import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/ui/board/action_bar.dart';
import 'package:todo_implementer/ui/board/glyphs.dart';

/// The Done when input's question, as on the web drawer.
const doneWhy = 'Start needs a done line: how will you tell this is done?';

/// The field and the button of [action].
class DoneWhenRow extends StatelessWidget {
  /// Creates the row; the sheet owns [text] and [focus].
  const new({
    required this.action,
    required this.text,
    required this.focus,
    required this.onRun,
    super.key,
  });

  /// The server's `done-when` action.
  final CardAction action;

  /// What he types.
  final TextEditingController text;

  /// Start asks for the text by focusing the field.
  final FocusNode focus;

  /// Runs the action.
  final ActionTap onRun;

  @override
  Widget build(BuildContext context) => ActionLine(
    action: action,
    onRun: onRun,
    row: (button, _) => Row(
      children: [
        Expanded(
          child: TextField(
            key: const Key('done-when-text'),
            controller: text,
            focusNode: focus,
            minLines: 1,
            maxLines: 3,
            // kuhy, 2026-12-20: a bare flag field did not say why Start waits,
            // nor that this is what it waits for.
            decoration: InputDecoration(
              prefixIcon: Icon(actionIcon(action.id)),
              labelText: doneWhy,
              hintText: 'e.g. the page shows the new menu',
            ),
          ),
        ),
        button,
      ],
    ),
  );
}
