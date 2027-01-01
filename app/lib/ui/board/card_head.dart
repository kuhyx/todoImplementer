/// The top of a card's sheet: title, meta line, why it needs kuhy, and its
/// parts. A slim sheet leaves it out until show all (`card_sheet.dart`), but
/// for the why that Claude's words do not say ([CardWhy.slim]).
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/card_tile.dart' show cardStatusIcon;
import 'package:todo_implementer/ui/board/glyphs.dart';
import 'package:todo_implementer/ui/board/part_edit.dart';
import 'package:todo_implementer/ui/board/prompt_buttons.dart';
import 'package:todo_implementer/ui/shade.dart';

/// Why the card waits for kuhy, in words under the meta line (kuhy,
/// 2026-12-22: "i ckick start ... and comes back to this status no messgae no
/// eerrror"; a Start the server took and then failed, "start: still not code:
/// ...", sat on the card as a bare glyph), or that its session says it is
/// done, which is his to check (21b9c44a-0, 2026-12-24: "when i open it it
/// does not have any question or anyhting"). Empty on any other card.
class CardWhy extends StatelessWidget {
  /// Creates the line.
  const new({required this.card, super.key});

  /// The card.
  final TaskCard card;

  /// The slim sheet shows the line too: Claude's words there do not say it.
  static bool slim(TaskCard card) =>
      card.status == 'finished' || (card.needs?.unseen ?? false);

  /// What the slim sheet says of [card] over Claude's words; empty: nothing.
  static String said(TaskCard card) => slim(card) ? _text(card) : '';

  /// The line; the server's own when the session ended ("Send resumes it").
  static String _text(TaskCard card) {
    if (card.status != 'finished') return card.needs?.text ?? '';
    return card.current.startsWith('the session ended')
        ? card.current
        : 'done?';
  }

  @override
  Widget build(BuildContext context) {
    final text = _text(card);
    if (text.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(top: AppSpacing.xs),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SelectableText(
            text,
            key: const Key('sheet-needs'),
            maxLines: 4,
            style: TextStyle(color: context.shade(statusColor(card.status))),
          ),
          // T1680: what Go would run, before he presses it
          if (card.needs?.command case final command?)
            SelectableText(
              command,
              key: const Key('sheet-command'),
              maxLines: 8,
              style: const TextStyle(fontFamily: 'monospace'),
            ),
        ],
      ),
    );
  }
}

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

  Widget _meta(BuildContext context, TaskCard card) {
    final muted = TextStyle(color: context.shade(AppPalette.mutedOnDark));
    return Row(
      children: [
        Icon(
          cardStatusIcon(card.status),
          key: ValueKey('sheet-status-${card.status}'),
          size: AppTextSize.body,
          color: context.shade(statusColor(card.status)),
        ),
        const SizedBox(width: AppSpacing.sm),
        if ([?card.repo, ...card.repos] case final repos when repos.isNotEmpty)
          Flexible(
            child: Text(
              repos.join(', '),
              style: muted,
              overflow: TextOverflow.ellipsis,
            ),
          ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text(card.heading, style: Theme.of(context).textTheme.titleMedium),
      // T2477: the model shows in one place, its picker below
      _meta(context, card),
      CardWhy(card: card),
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

/// The board's [now] asks or says something the open sheet's [shown] does not.
bool asksAnew(TaskCard now, TaskCard shown) =>
    promptOf(now) != promptOf(shown) ||
    CardWhy.said(now) != CardWhy.said(shown);
