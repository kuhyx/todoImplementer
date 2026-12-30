/// Names a card or a column of the page, so that a click on it that hits no
/// button can say where it landed (`sync/click_names.dart`).
library;

import 'package:flutter/widgets.dart';

/// A part of the page that has a name of its own. It takes no taps.
class ClickPlace extends StatelessWidget {
  /// A card in the grid.
  const new card(String this.card, {required this.child, super.key})
    : column = null,
      open = false;

  /// The sheet of an open card.
  const new open(String this.card, {required this.child, super.key})
    : column = null,
      open = true;

  /// A column of the board.
  const new column(String this.column, {required this.child, super.key})
    : card = null,
      open = false;

  /// The card's title; null for a column.
  final String? card;

  /// The column's name; null for a card.
  final String? column;

  /// The card's sheet, not its tile.
  final bool open;

  /// What the place shows.
  final Widget child;

  @override
  Widget build(BuildContext context) => MetaData(
    metaData: this,
    // in the path of every click on it, and in nobody's way
    behavior: HitTestBehavior.translucent,
    child: child,
  );
}
