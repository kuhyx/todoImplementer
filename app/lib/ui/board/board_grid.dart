/// The card grid of one column: its cards and his own sessions as one list,
/// in the picked sort. The grid pages sideways, never vertically (R7).
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/board_view.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/card_tile.dart';
import 'package:todo_implementer/ui/board/session_card_tile.dart';
import 'package:todo_implementer/ui/pc_input.dart';

/// The column grid.
class BoardGrid extends StatelessWidget {
  /// Creates the grid.
  const new({
    required this.tiles,
    required this.onOpen,
    this.relay,
    this.onSession,
    this.columns,
    super.key,
  });

  /// Opens a session on the Sessions page (null: the tile does nothing).
  final ValueChanged<String>? onSession;

  /// Tiles per row; by the window's width when null.
  final int? columns;

  /// The column's tiles, in order.
  final List<BoardTile> tiles;

  /// Opens a card's sheet.
  final ValueChanged<TaskCard> onOpen;

  /// Loads the tiles' note images.
  final BoardRelay? relay;

  @override
  Widget build(BuildContext context) {
    return MousePager(
      child: FitGrid(
        itemCount: tiles.length,
        columns: columns ?? (MediaQuery.sizeOf(context).width < 600 ? 2 : 4),
        minSquare: 0.6,
        itemBuilder: (_, i) {
          final (:card, :session) = tiles[i];
          if (card != null) {
            return CardTile(
              key: ValueKey('card-${card.id}'),
              card: card,
              relay: relay,
              onOpen: () => onOpen(card),
            );
          }
          return SessionCardTile(
            key: ValueKey('session-card-${session!.id}'),
            session: session,
            onOpen: () => onSession?.call(session.id),
          );
        },
      ),
    );
  }
}
