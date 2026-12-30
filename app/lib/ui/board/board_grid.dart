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
import 'package:todo_implementer/ui/click_place.dart';
import 'package:todo_implementer/ui/pc_input.dart';

/// The least height of a tile that has its row alone: that of two side by
/// side. By its own width it would be so tall that a half-width window shows
/// half the cards.
const kLoneTile = 108.0;

/// The column grid.
class BoardGrid extends StatelessWidget {
  /// Creates the grid.
  const new({
    required this.tiles,
    required this.onOpen,
    this.relay,
    this.onSession,
    this.onSessionDone,
    this.columns,
    super.key,
  });

  /// Opens a session on the Sessions page (null: the tile does nothing).
  final ValueChanged<BoardSession>? onSession;

  /// Marks a session that says it is done as done (null: no button).
  final ValueChanged<BoardSession>? onSessionDone;

  /// Tiles per row; by the window's width when null.
  final int? columns;

  /// Tiles per row of a column that has the window's width.
  static int across(BuildContext context) =>
      MediaQuery.sizeOf(context).width < 600 ? 2 : 4;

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
        columns: columns ?? across(context),
        minSquare: columns == 1 ? 0 : 0.6,
        labelHeight: columns == 1 ? kLoneTile : 0,
        itemBuilder: (_, i) {
          final (:card, :session) = tiles[i];
          if (card != null) {
            return ClickPlace.card(
              card.name,
              child: CardTile(
                key: ValueKey('card-${card.id}'),
                card: card,
                relay: relay,
                onOpen: () => onOpen(card),
              ),
            );
          }
          return ClickPlace.card(
            session!.name,
            child: SessionCardTile(
              key: ValueKey('session-card-${session.id}'),
              session: session,
              relay: relay,
              onOpen: () => onSession?.call(session),
              onDone: onSessionDone == null
                  ? null
                  : () => onSessionDone?.call(session),
            ),
          );
        },
      ),
    );
  }
}
