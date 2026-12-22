/// The card grid of one column with the web board's repo groups: every
/// sort but Least effort puts a repo head tile (repo name and count) before
/// that repo's cards. The grid pages sideways, never vertically (R7).
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/board_view.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/card_tile.dart';
import 'package:todo_implementer/ui/board/session_card_tile.dart';
import 'package:todo_implementer/ui/pc_input.dart';

/// One grid cell: a group head, a card or one of his own sessions.
typedef GridItem = ({CardGroup? head, TaskCard? card, BoardSession? session});

/// The cells: [sessions] first (above the cards, as on the web board), then
/// [groups], heads first in each labelled group.
List<GridItem> gridItems(
  List<CardGroup> groups, [
  List<BoardSession> sessions = const [],
]) => [
  for (final x in sessions) (head: null, card: null, session: x),
  for (final g in groups) ...[
    if (!g.flat) (head: g, card: null, session: null),
    for (final c in g.cards) (head: null, card: c, session: null),
  ],
];

/// The column grid.
class BoardGrid extends StatelessWidget {
  /// Creates the grid.
  const new({
    required this.groups,
    required this.onOpen,
    this.relay,
    this.sessions = const [],
    this.onSession,
    this.columns,
    super.key,
  });

  /// His own sessions in the column, before its cards.
  final List<BoardSession> sessions;

  /// Opens a session on the Sessions page (null: the tile does nothing).
  final ValueChanged<String>? onSession;

  /// Tiles per row; by the window's width when null.
  final int? columns;

  /// The column's groups.
  final List<CardGroup> groups;

  /// Opens a card's sheet.
  final ValueChanged<TaskCard> onOpen;

  /// Loads the tiles' note images.
  final BoardRelay? relay;

  @override
  Widget build(BuildContext context) {
    final items = gridItems(groups, sessions);
    return MousePager(
      child: FitGrid(
        itemCount: items.length,
        columns: columns ?? (MediaQuery.sizeOf(context).width < 600 ? 2 : 4),
        minSquare: 0.6,
        itemBuilder: (_, i) {
          final item = items[i];
          if (item.session case final session?) {
            return SessionCardTile(
              key: ValueKey('session-card-${session.id}'),
              session: session,
              onOpen: () => onSession?.call(session.id),
            );
          }
          if (item.card case final card?) {
            return CardTile(
              key: ValueKey('card-${card.id}'),
              card: card,
              relay: relay,
              onOpen: () => onOpen(card),
            );
          }
          return _GroupHead(group: item.head!);
        },
      ),
    );
  }
}

class _GroupHead extends StatelessWidget {
  const new({required this.group});

  final CardGroup group;

  @override
  Widget build(BuildContext context) {
    final repo = group.repo;
    return Container(
      key: ValueKey('group-${repo ?? yours}'),
      decoration: BoxDecoration(
        border: Border.all(color: AppPalette.lineDark),
        borderRadius: BorderRadius.circular(AppRadius.md),
      ),
      padding: const EdgeInsets.all(AppSpacing.sm),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Icon(repo == null ? Icons.person_outline : Icons.folder_outlined),
          if (repo != null)
            Text(
              repo.split('/').last,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              textAlign: TextAlign.center,
            ),
          Badge.count(
            count: group.cards.length,
            child: const SizedBox.square(dimension: AppSpacing.md),
          ),
        ],
      ),
    );
  }
}
