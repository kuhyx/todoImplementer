/// The top of a card's sheet: title, meta line, why it needs kuhy, and its
/// parts. A slim sheet leaves it out until show all (`card_sheet.dart`).
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/card_tile.dart' show cardStatusIcon;
import 'package:todo_implementer/ui/board/glyphs.dart';
import 'package:todo_implementer/ui/board/part_edit.dart';

/// The head of [card]'s sheet.
class CardHead extends StatelessWidget {
  /// Creates the head.
  const new({
    required this.card,
    required this.relay,
    required this.onError,
    super.key,
  });

  /// The card.
  final TaskCard card;

  /// Where a part's edit goes.
  final BoardRelay relay;

  /// Records a failed edit.
  final void Function(RelayFailed failure) onError;

  Widget _meta(TaskCard card) {
    const muted = TextStyle(color: AppPalette.mutedOnDark);
    return Row(
      children: [
        Icon(
          cardStatusIcon(card.status),
          key: ValueKey('sheet-status-${card.status}'),
          size: AppTextSize.body,
          color: statusColor(card.status),
        ),
        const SizedBox(width: AppSpacing.sm),
        if (card.repo case final repo?)
          Flexible(
            child: Text(repo, style: muted, overflow: TextOverflow.ellipsis),
          ),
      ],
    );
  }

  /// Why the card needs kuhy, in words under the meta line (kuhy, 2026-12-22:
  /// "i ckick start ... and comes back to this status no messgae no eerrror";
  /// a Start the server took and then failed, "start: still not code: ...",
  /// sat on the card as a bare glyph). Null outside Needs you.
  Widget? _needLine(TaskCard card) {
    final text = card.needs?.text ?? '';
    if (text.isEmpty) return null;
    return Padding(
      padding: const EdgeInsets.only(top: AppSpacing.xs),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SelectableText(
            text,
            key: const Key('sheet-needs'),
            maxLines: 4,
            style: const TextStyle(color: AppPalette.warning),
          ),
          // T1680: what Go would run, before he presses it
          if (card.needs?.command case final command?)
            SelectableText(
              command,
              key: const Key('sheet-command'),
              maxLines: 4,
              style: const TextStyle(fontFamily: 'monospace'),
            ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text(card.title, style: Theme.of(context).textTheme.titleMedium),
      // T2477: the model shows in one place, its picker below
      _meta(card),
      ?_needLine(card),
      if (card.parts.isNotEmpty)
        ConstrainedBox(
          // the parts and their pens (856c0f0a) above the feed
          constraints: BoxConstraints(
            maxHeight: MediaQuery.sizeOf(context).height * 0.3,
          ),
          child: SingleChildScrollView(
            child: PartEdits(card: card, relay: relay, onError: onError),
          ),
        ),
    ],
  );
}
