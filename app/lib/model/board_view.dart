/// Filtering and sorting of the board.
library;

import 'package:flutter/foundation.dart';
import 'package:fuzzy_search/fuzzy_search.dart';
import 'package:todo_implementer/model/backlog_order.dart';
import 'package:todo_implementer/model/board.dart';

/// The repo filter value for cards without a repo.
const yours = '__yours__';

/// The repo filter value for cards that the Activity app suggested.
const suggested = '__suggested__';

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
  const new({this.query = '', this.repo = '', this.sort, this.column});

  /// Search words.
  final String query;

  /// Repo filter: '' all, [yours], [suggested], or `owner/name`.
  final String repo;

  /// The picked sort order, for every column; null until he picks one: each
  /// column then has its own (see [sortOf]).
  final BoardSort? sort;

  /// Chosen column; null picks one (see [activeColumn]).
  final String? column;

  /// The order [column] stands in: the picked one, else last done first in
  /// Done (kuhy, 2026-12-29) and least effort in the others.
  BoardSort sortOf(String column) =>
      sort ?? (column == 'done' ? BoardSort.updated : BoardSort.effort);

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

/// The texts of a tile a search looks in: a card's title, repo, id, last words
/// and question, and the titles of its parts (a repo has one card, so a task
/// is found by its own words, kuhy, 2026-12-29); a session's title, project
/// and last words.
List<String?> searchTexts(BoardTile t) => switch (t) {
  (:final card?, session: _) => [
    card.title,
    card.short,
    if (card.repos.isEmpty) card.repo ?? 'yours',
    ...card.repos,
    card.id,
    card.current,
    card.needs?.text,
    if (card.suggested) 'suggested by the Activity app',
    for (final p in card.parts) p.title,
  ],
  (card: _, :final session?) => [
    session.title,
    session.short,
    session.project,
    session.current,
  ],
  _ => const [],
};

bool _inRepo(TaskCard c, ViewState s) => switch (s.repo) {
  '' => true,
  yours => c.repo == null && c.repos.isEmpty,
  suggested => c.suggested,
  final r => c.repo == r || c.repos.contains(r),
};

/// One tile of a column: a task card or one of his own sessions.
typedef BoardTile = ({TaskCard? card, BoardSession? session});

/// What a tile sorts by.
typedef _Key = ({
  int question,
  int effort,
  int priority,
  double cost,
  double start,
  int updated,
  String title,
  String id,
});

/// A tile's place in Running, by its start with the newest last: there every
/// session updates all the time and none may move. 0 in the other columns.
double _start(String column, double? started) =>
    column == 'running' ? started ?? double.maxFinite : 0;

_Key _cardKey(TaskCard c) => (
  question: c.needs?.category == 'questions' ? 0 : 1,
  effort: c.needs?.effort ?? 0,
  priority: _priorityRank[c.priority] ?? 4,
  cost: c.costUsd,
  start: _start(c.column, c.started),
  updated: c.updated ?? 0,
  title: c.name.toLowerCase(),
  id: c.id,
);

/// A session has no priority and no known cost: it counts as medium, the
/// board's default, and as free.
_Key _sessionKey(BoardSession x) => (
  question: 1,
  effort: 0,
  priority: _priorityRank['medium']!,
  cost: 0,
  start: _start(x.column, x.started),
  updated: x.updated ?? 0,
  title: x.name.toLowerCase(),
  id: x.id,
);

int _compare(BoardSort sort, _Key a, _Key b) {
  final priority = a.priority - b.priority;
  final start = a.start.compareTo(b.start);
  final updated = b.updated - a.updated;
  final title = a.title.compareTo(b.title);
  for (final r in [
    ...switch (sort) {
      BoardSort.effort => [
        a.question - b.question,
        a.effort - b.effort,
        start,
        priority,
      ],
      BoardSort.priority => [priority, start],
      BoardSort.updated => const <int>[],
      BoardSort.cost => [b.cost.compareTo(a.cost), start],
      BoardSort.title => [title, start],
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

/// [cards] in [sort] order, ties broken by the start in Running, then update
/// time, title and id.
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

/// The line under a card's title: its repo, or the task it is on when the
/// title is the repo's name already (kuhy, 2026-12-28); else its last words.
/// Nothing when the title starts with the repo: a request many repos got.
/// With more tasks still open, their number comes first. One task over
/// several repos names them all.
/// In Done the status is a glyph, never words here, and a finished note of
/// many repos (it has none itself) says its day.
String cardLine(TaskCard c) {
  final repo = c.repo?.split('/').last ?? '';
  final done = c.column == 'done';
  if (repo.isEmpty && done && c.umbrella != null) {
    return dayOf(c.updated, DateTime.now());
  }
  if (c.repos.isNotEmpty) {
    return c.repos.map((r) => r.split('/').last).join(', ');
  }
  final name = c.name.toLowerCase();
  if (name.startsWith('${repo.toLowerCase()}:')) return '';
  if (repo.isEmpty || repo.toLowerCase() != name) return repo;
  final part =
      c.parts.where((p) => p.state == 'working').firstOrNull ??
      c.parts.where((p) => !{'held', 'done'}.contains(p.state)).firstOrNull ??
      c.parts.lastOrNull;
  if (done) return part?.title ?? '';
  final left = c.parts
      .where((p) => !{'held', 'done', 'built'}.contains(p.state))
      .length;
  final line = [
    part?.title ?? '',
    c.current,
    repo,
  ].firstWhere((t) => t.isNotEmpty);
  return left > 1 ? '$left tasks: $line' : line;
}

const _months = [
  'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', //
  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec',
];

/// The day of [updated] (epoch s): 29 Dec, with the year when it is not
/// [now]'s; '' when it is null.
String dayOf(int? updated, DateTime now) {
  if (updated == null) return '';
  final at = DateTime.fromMillisecondsSinceEpoch(updated * 1000);
  final day = '${at.day} ${_months[at.month - 1]}';
  return at.year == now.year ? day : '$day ${at.year}';
}

/// Every column with its filtered tiles in order ([ViewState.sortOf]), but
/// Backlog keeps its own ([backlogOrder]; the server puts no session there).
/// A session shows only with no repo filter (it has no note). The search runs
/// over all columns at once and always keeps at least the closest tile.
List<ColumnView> buildView(Board board, ViewState s) {
  final found = fuzzyFilter(s.query, <BoardTile>[
    for (final c in board.tasks)
      if (_inRepo(c, s)) (card: c, session: null),
    if (s.repo.isEmpty)
      for (final x in board.sessions) (card: null, session: x),
  ], searchTexts);
  final visible = [for (final t in found) ?t.card];
  final sessions = [for (final t in found) ?t.session];
  return [
    for (final col in board.columns)
      ColumnView(col, switch (sortTiles(
        visible.where((c) => c.column == col.id),
        sessions.where((x) => x.column == col.id),
        s.sortOf(col.id),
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

/// The column to show: the chosen one (unless a search found cards in other
/// columns only), else Needs you when it has cards, else the first non-empty
/// one, else backlog.
String activeColumn(List<ColumnView> view, ViewState s) {
  final chosen = s.column;
  final elsewhere =
      (s.query.trim().isNotEmpty || s.repo == suggested) &&
      view.any((v) => v.total > 0) &&
      !view.any((v) => v.column.id == chosen && v.total > 0);
  if (chosen != null && !elsewhere) return chosen;
  for (final v in view) {
    if (v.column.id == 'needs_you' && v.total > 0) return v.column.id;
  }
  for (final v in view) {
    if (v.total > 0) return v.column.id;
  }
  return 'backlog';
}

/// Repo filter options: (value, card count), all first, then Suggested and
/// Yours when they have some.
List<(String, int)> repoOptions(Board board) {
  int count(String r) =>
      board.tasks.where((c) => _inRepo(c, ViewState(repo: r))).length;
  final mine = count(yours);
  final ideas = board.tasks.where((c) => c.suggested).length;
  return [
    ('', board.tasks.length),
    if (ideas > 0) (suggested, ideas),
    if (mine > 0) (yours, mine),
    for (final r in board.repos) (r, count(r)),
  ];
}
