/// Where the board's columns stand: side by side from [kAllColumns], an empty
/// one as a strip, and in a narrower window one at a time.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/board_view.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/board_grid.dart';
import 'package:todo_implementer/ui/board/board_header.dart';
import 'package:todo_implementer/ui/shade.dart';

/// The width from which every column shows at once, its tab as its head: half
/// of his screen (1,280 px) has what runs beside what waits for him.
const kAllColumns = 900.0;

/// The least width of a tile beside the other columns.
const _tileWidth = 180;

/// The most tiles in a row of one column, however wide it is.
const _mostAcross = 8;

/// What a column with no cards says.
String _nothing(String column) => switch (column) {
  'needs_you' => 'Nothing waits for you',
  'running' => 'Nothing runs now',
  'done' => 'Nothing is done yet',
  _ => 'Nothing is planned',
};

/// The cards of the columns on screen.
class BoardColumns extends StatelessWidget {
  /// Creates the columns.
  const new({
    required this.view,
    required this.state,
    required this.active,
    required this.strips,
    required this.width,
    required this.relay,
    required this.onOpen,
    this.onSession,
    super.key,
  });

  /// Filtered columns.
  final List<ColumnView> view;

  /// The picked sorts.
  final ViewState state;

  /// The one column on screen; null when all are.
  final String? active;

  /// A column with no cards is a strip under its head and leaves its room to
  /// those with cards.
  final bool strips;

  /// The room of all columns.
  final double width;

  /// Loads the tiles' note images.
  final BoardRelay relay;

  /// Opens a card's sheet.
  final ValueChanged<TaskCard> onOpen;

  /// Opens a session on the Sessions page.
  final ValueChanged<String>? onSession;

  @override
  Widget build(BuildContext context) => switch (active) {
    null => _side(context),
    'running' => _pinned(context),
    final id => _column(context, view.firstWhere((v) => v.column.id == id)),
  };

  Widget _column(BuildContext context, ColumnView v, {int? columns}) =>
      v.total == 0
      ? Center(
          // words, not a big icon: that one looked like a button
          child: Text(
            _nothing(v.column.id),
            key: const Key('empty-column'),
            style: TextStyle(color: context.shade(AppPalette.mutedOnDark)),
          ),
        )
      : BoardGrid(
          // the sort is in the key: a new order starts on its first page
          key: ValueKey(
            'grid-${v.column.id}-${state.sortOf(v.column.id).name}',
          ),
          tiles: v.tiles,
          onOpen: onOpen,
          relay: relay,
          onSession: onSession,
          columns: columns,
        );

  Widget _side(BuildContext context) {
    final open = view.where((v) => !strips || v.total > 0).length;
    final each = (width - (view.length - open) * kStrip) / open;
    return Row(
      children: [
        for (final v in view)
          // keyed: a column keeps its page when another one opens or closes
          if (strips && v.total == 0)
            SizedBox(key: ValueKey('side-${v.column.id}'), width: kStrip)
          else
            Expanded(
              key: ValueKey('side-${v.column.id}'),
              child: _column(
                context,
                v,
                columns: (each ~/ _tileWidth).clamp(1, _mostAcross),
              ),
            ),
      ],
    );
  }

  /// The Running tab of a narrow window: what waits for him stays above what
  /// runs, also on its next pages. Each part gets room by its rows.
  Widget _pinned(BuildContext context) {
    Widget part(ColumnView v) => Expanded(
      // keyed: what runs keeps its page when the first card starts to wait
      key: ValueKey('part-${v.column.id}'),
      flex: (v.total / BoardGrid.across(context)).ceil().clamp(1, 3),
      child: _column(context, v),
    );
    return Column(
      children: [
        for (final v in view)
          if (v.column.id == 'needs_you' && v.total > 0) ...[
            part(v),
            const SizedBox(height: AppSpacing.sm),
          ],
        for (final v in view)
          if (v.column.id == 'running') part(v),
      ],
    );
  }
}
