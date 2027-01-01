/// One card in the grid: the note's title (kuhy's own content), its repo or
/// its task ([cardLine]), and glyphs for status, what it needs, route and
/// tier. Tapping opens the card sheet with the actions.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/board_view.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/file_buttons.dart';
import 'package:todo_implementer/ui/board/glyphs.dart';
import 'package:todo_implementer/ui/board/step_line.dart';
import 'package:todo_implementer/ui/board/tile_age.dart';
import 'package:todo_implementer/ui/shade.dart';

/// The grid cell of one card.
class CardTile extends StatelessWidget {
  /// Creates the tile.
  const new({required this.card, required this.onOpen, this.relay, super.key});

  /// The card.
  final TaskCard card;

  /// Opens the card sheet.
  final VoidCallback onOpen;

  /// Loads the first note image as a thumbnail (T2535); none without it.
  final BoardRelay? relay;

  @override
  Widget build(BuildContext context) {
    final color = context.shade(statusColor(card.status));
    final needs = card.needs;
    final line = cardLine(card);
    // a card named as its repo may have these words in its line already
    final step = line.endsWith(card.step?.text ?? '') ? null : card.step;
    final file = MadeFile.ofCard(relay, card);
    return Semantics(
      button: true,
      label: [
        card.name,
        if (line.isNotEmpty && line != card.current) line,
        card.current,
        if (step != null && step.text != card.current) stepWords(step),
        if (card.openNotes > 1) '${card.openNotes} notes',
        ?needs?.text,
        if (card.suggested) SuggestedMark.word,
      ].join('. '),
      excludeSemantics: true,
      customSemanticsActions: file?.spoken,
      child: AppCard(
        onTap: onOpen,
        padding: const EdgeInsets.all(AppSpacing.sm),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    child: Text(
                      card.name,
                      maxLines: step == null ? 4 : 2,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        color: context.shade(AppPalette.textOnDark),
                        fontSize: AppTextSize.label,
                      ),
                    ),
                  ),
                  // Written offline, sent on the next sync (T2604).
                  if (card.status == 'unsent')
                    Tooltip(
                      message: 'unsent',
                      child: Icon(
                        Icons.cloud_upload_outlined,
                        key: const Key('card-unsent'),
                        size: AppTextSize.body,
                        color: context.shade(AppPalette.mutedOnDark),
                      ),
                    ),
                ],
              ),
            ),
            if (step == null && line.isNotEmpty)
              Text(
                line,
                key: const Key('card-line'),
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  color: context.shade(AppPalette.mutedOnDark),
                  fontSize: AppTextSize.caption,
                ),
              ),
            if (step != null) StepLine(step),
            const SizedBox(height: AppSpacing.xs),
            _Badges(
              card: card,
              color: context.shade(color),
              file: file,
              line: step == null ? '' : line,
            ),
          ],
        ),
      ),
    );
  }
}

/// Glyph of a card's status, as a session card's kind glyph (kuhy,
/// 2026-12-14: every card in one format).
IconData cardStatusIcon(String status) => switch (status) {
  'working' ||
  'shipping' ||
  'queued' ||
  'waiting_phone_update' => Icons.autorenew,
  'needs_you' || 'paused_limit' => Icons.priority_high,
  'backlog' || 'yours' || 'unsent' => Icons.radio_button_unchecked,
  // a session that says it is done only claims it (Needs you until he
  // checks): its flag, never the Done check (kuhy, 2026-12-22: "if it is
  // not done yet why doe sit show in done column?")
  'finished' => Icons.flag_outlined,
  // he closed it himself: its own glyph, so the words need no line
  'done_manually' => Icons.done_all,
  _ => Icons.check_circle_outline,
};

/// The session tile's bottom row: the status glyph, then the terminal glyph.
class _Badges extends StatelessWidget {
  const new({
    required this.card,
    required this.color,
    required this.line,
    this.file,
  });

  final TaskCard card;
  final Color color;

  /// The repo of a card with a step: the step has its line.
  final String line;
  final MadeFile? file;

  @override
  Widget build(BuildContext context) {
    final status = Icon(
      cardStatusIcon(card.status),
      key: ValueKey('card-status-${card.status}'),
      size: AppTextSize.body,
      color: color,
    );
    return Row(
      children: [
        if (card.status == 'done_manually')
          Tooltip(message: 'manual', child: status)
        else
          status,
        if (card.suggested) ...[
          const SizedBox(width: AppSpacing.xs),
          const SuggestedMark(),
        ],
        if (card.umbrella case final u?) ...[
          const SizedBox(width: AppSpacing.xs),
          Text(
            '${u.done}/${u.total}',
            key: const Key('card-kids'),
            style: TextStyle(
              color: context.shade(AppPalette.mutedOnDark),
              fontSize: AppTextSize.caption,
            ),
          ),
        ],
        // Two notes of one repo are one card: without the number the board
        // looks short of notes next to the todo app (19c45736).
        if (card.openNotes > 1) ...[
          const SizedBox(width: AppSpacing.sm),
          Icon(
            Icons.sticky_note_2_outlined,
            size: AppTextSize.body,
            color: context.shade(AppPalette.mutedOnDark),
          ),
          const SizedBox(width: AppSpacing.xs),
          Text(
            '${card.openNotes}',
            key: const Key('card-notes'),
            style: TextStyle(
              color: context.shade(AppPalette.mutedOnDark),
              fontSize: AppTextSize.caption,
            ),
          ),
        ],
        TileRepo(line),
        if (file case final file?) FileButtons(file: file, small: true),
        TileAge(card.updated),
        Icon(
          Icons.terminal,
          size: AppTextSize.body,
          color: context.shade(AppPalette.mutedOnDark),
        ),
      ],
    );
  }
}
