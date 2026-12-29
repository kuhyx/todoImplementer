/// The card sheet's message row: attach, the box, send, and what stands
/// after send (`card_sheet.dart`). The wait's words go on a line above it.
library;

import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/ui/board/action_bar.dart';
import 'package:todo_implementer/ui/board/image_attach.dart';
import 'package:todo_implementer/ui/board/image_strip.dart';

/// The row of the [send] action.
class SendStrip extends StatelessWidget {
  /// Creates the row. Its key keeps the box's focus as the rows above change.
  const new({
    required this.send,
    required this.onRun,
    required this.images,
    required this.message,
    this.before,
    this.after,
    super.key,
  });

  /// The server's send action.
  final CardAction send;

  /// Runs it.
  final ActionTap onRun;

  /// The images that go with the message.
  final ImageAttach images;

  /// The message.
  final TextEditingController message;

  /// Stands between the box and send: the last failure's glyph.
  final Widget? before;

  /// Stands after send: the button that opens the panel.
  final Widget? after;

  @override
  Widget build(BuildContext context) => ActionLine(
    action: send,
    onRun: onRun,
    row: (button, run) => ImageStrip(
      attach: images,
      prefix: 'sheet',
      onSend: run,
      field: TextField(
        key: const Key('send-text'),
        controller: message,
        contentInsertionConfiguration: images.paste,
        minLines: 1,
        maxLines: 5,
      ),
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [?before, button, ?after],
      ),
    ),
  );
}
