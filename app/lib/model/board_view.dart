/// Filtering and sorting of the board.
library;

import 'package:flutter/foundation.dart';
import 'package:todo_implementer/model/backlog_order.dart';
import 'package:todo_implementer/model/board.dart';

/// The repo filter value for cards without a repo.
const yours = '__yours__';

/// Sort orders.
enum BoardSort {
  /// Least effort: open questions first, then fewest clicks.
  effort,

  /// Priority, urgent first.
  priority,

  /// Most recently updated first.
  updated,

  /// Highest cost first.
  cost,

  /// Alphabetical.
  title,
}

/// What the toolbar selects.
@immutable
class ViewState {
  /// Creates a state.
  const new({
    this.query = '',
    this.repo = '',
    this.sort = BoardSort.effort,
    this.column,
  });

  /// Search words.
  final String query;

  /// Repo filter: '' all, [yours], or `owner/name`.
  final String repo;

  /// Sort order.
  final BoardSort sort;

  /// Chosen column; null picks one (see [activeColumn]).
  final String? column;

  /// A copy with the given fields replaced.
  ViewState copyWith({
    String? query,
    String? repo,
    BoardSort? sort,
    String? column,
  }) => ViewState(
    query: query ?? this.query,
    repo: repo ?? this.repo,
    sort: sort ?? this.sort,
    column: column ?? this.column,
  );
}

const _priorityRank = {
  'urgent': 0,
  'high': 1,
  'medium': 2,
  'normal': 2,
  'low': 3,
};

/// True when every character of [needle] appears in [hay] in order
/// (case-insensitive).
bool fuzzyMatch(String needle, String hay) {
  final n = needle.toLowerCase();
  final h = hay.toLowerCase();
  var at = 0;
  for (final ch in n.split('')) {
    at = h.indexOf(ch, at);
    if (at < 0) return false;
    at++;
  }
  return true;
}

/// The text a search runs over.
String searchText(TaskCard c) => [
  c.title,
  c.repo ?? 'yours',
  c.id,
  c.current,
  c.needs?.text ?? '',
].join(' ');

bool _matches(TaskCard c, ViewState s) {
  final repoOk = switch (s.repo) {
    '' => true,
    yours => c.repo == null,
    final r => c.repo == r,
  };
  if (!repoOk) return false;
  final text = searchText(c);
  return s.query
      .split(RegExp(r'\s+'))
      .where((w) => w.isNotEmpty)
      .every((w) => fuzzyMatch(w, text));
}

/// One tile of a column: a task card or one of his own sessions.
typedef BoardTile = ({TaskCard? card, BoardSession? session});

/// What a tile sorts by.
typedef _Key = ({
  int question,
  int effort,
  int priority,
  double cost,
  int updated,
  String title,
  String id,
});

_Key _cardKey(TaskCard c) => (
  question: c.needs?.category == 'questions' ? 0 : 1,
  effort: c.needs?.effort ?? 0,
  priority: _priorityRank[c.priority] ?? 4,
  cost: c.costUsd,
  updated: c.updated ?? 0,
  title: c.title.toLowerCase(),
  id: c.id,
);

/// A session has no priority and no known cost: it counts as medium, the
/// board's default, and as free.
_Key _sessionKey(BoardSession x) => (
  question: 1,
  effort: 0,
  priority: _priorityRank['medium']!,
  cost: 0,
  updated: x.updated ?? 0,
  title: x.title.toLowerCase(),
  id: x.id,
);

int _compare(BoardSort sort, _Key a, _Key b) {
  final priority = a.priority - b.priority;
  final updated = b.updated - a.updated;
  final title = a.title.compareTo(b.title);
  for (final r in [
    ...switch (sort) {
      BoardSort.effort => [
        a.question - b.question,
        a.effort - b.effort,
        priority,
      ],
      BoardSort.priority => [priority],
      BoardSort.updated => const <int>[],
      BoardSort.cost => [b.cost.compareTo(a.cost)],
      BoardSort.title => [title],
    },
    updated,
    title,
  ]) {
    if (r != 0) return r;
  }
  return a.id.compareTo(b.id);
}

List<T> _sorted<T>(Iterable<T> items, _Key Function(T) key, BoardSort sort) {
  final keyed = [for (final x in items) (key(x), x)]
    ..sort((a, b) => _compare(sort, a.$1, b.$1));
  return [for (final (_, x) in keyed) x];
}

/// [cards] in [sort] order, ties broken by update time, title and id.
List<TaskCard> sortCards(List<TaskCard> cards, BoardSort sort) =>
    _sorted(cards, _cardKey, sort);

/// [cards] and [sessions] as one list in [sort] order: a session obeys the
/// picked sort like a card, and no sort groups by repo (4789e9db-0).
List<BoardTile> sortTiles(
  Iterable<TaskCard> cards,
  Iterable<BoardSession> sessions,
  BoardSort sort,
) => _sorted<BoardTile>(
  [
    for (final c in cards) (card: c, session: null),
    for (final x in sessions) (card: null, session: x),
  ],
  (t) => t.card == null ? _sessionKey(t.session!) : _cardKey(t.card!),
  sort,
);

/// One column after filters: its tiles in order, and how many show.
@immutable
class ColumnView {
  /// Creates the view.
  const new(this.column, this.tiles);

  /// The column header.
  final BoardColumn column;

  /// Visible cards and his own sessions, in the order the column draws them.
  final List<BoardTile> tiles;

  /// The task cards among [tiles].
  List<TaskCard> get cards => [for (final t in tiles) ?t.card];

  /// His own sessions among [tiles].
  List<BoardSession> get sessions => [for (final t in tiles) ?t.session];

  /// Cards and sessions together (the tab's badge).
  int get total => tiles.length;
}

/// A session shows only with no repo filter (it has no note), and matches
/// the search over its title, project and last words .
bool _sessionMatches(BoardSession x, ViewState s) {
  if (s.repo.isNotEmpty) return false;
  final text = '${x.title} ${x.project} ${x.current}';
  return s.query
      .split(RegExp(r'\s+'))
      .where((w) => w.isNotEmpty)
      .every((w) => fuzzyMatch(w, text));
}

/// Every column with its filtered tiles in order: the picked sort, but
/// Backlog keeps its own ([backlogOrder]; the server puts no session there).
List<ColumnView> buildView(Board board, ViewState s) {
  final visible = board.tasks.where((c) => _matches(c, s)).toList();
  final sessions = board.sessions.where((x) => _sessionMatches(x, s)).toList();
  return [
    for (final col in board.columns)
      ColumnView(col, switch (sortTiles(
        visible.where((c) => c.column == col.id),
        sessions.where((x) => x.column == col.id),
        s.sort,
      )) {
        final tiles when col.id == 'backlog' => [
          for (final t in tiles)
            if (t.session != null) t,
          for (final c in backlogOrder([for (final t in tiles) ?t.card]))
            (card: c, session: null),
        ],
        final tiles => tiles,
      }),
  ];
}

/// The column to show: the chosen one, else Needs you when it has cards,
/// else the first non-empty one, else backlog.
String activeColumn(List<ColumnView> view, ViewState s) {
  if (s.column != null) return s.column!;
  for (final v in view) {
    if (v.column.id == 'needs_you' && v.total > 0) return v.column.id;
  }
  for (final v in view) {
    if (v.total > 0) return v.column.id;
  }
  return 'backlog';
}

/// Repo filter options: (value, card count), all first, then Yours.
List<(String, int)> repoOptions(Board board) {
  int count(String? r) => board.tasks.where((c) => c.repo == r).length;
  final mine = count(null);
  return [
    ('', board.tasks.length),
    if (mine > 0) (yours, mine),
    for (final r in board.repos) (r, count(r)),
  ];
}
