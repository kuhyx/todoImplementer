/// What a finished todo note cost.
/// Python: `tokens/audit/notes.py`, `notes_collect.py` and `notes_cost.py`.
///
/// `usd_per_note` is everything that the notes which ended in the window ever
/// cost, over the ones of them that are done and have a session.
/// `note_linked_usd_share` says how much of the spend has a note: how far to
/// trust that number.
library;

import 'dart:convert';

import 'package:crypto/crypto.dart';
import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/audit/cache.dart';
import 'package:token_store/src/audit/model.dart';
import 'package:token_store/src/audit/notes_backlog.dart';
import 'package:token_store/src/audit/notes_link.dart';
import 'package:token_store/src/audit/notes_scan.dart';
import 'package:token_store/src/audit/reader.dart';
import 'package:token_store/src/audit/records.dart';
import 'package:token_store/src/audit/table.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/places.dart';
import 'package:token_store/src/pool.dart';
import 'package:token_store/src/prices.dart';
import 'package:token_store/src/record.dart';

const int _top = 15;
const int _titleLength = 60;
const int _pool = 32;

/// Dollars at list price, and tokens of all kinds.
typedef Spend = ({double usd, int tokens});

/// A note with what all its sessions spent.
typedef NoteRow = ({Note note, List<String> sessions, double usd, int tokens});

/// The notes, their sessions and the spend of these.
typedef NoteCosts = ({
  List<Note> notes,
  Map<String, Link> links,
  List<NoteRow> rows,
});

Spend _plus(Spend a, Spend b) =>
    (usd: a.usd + b.usd, tokens: a.tokens + b.tokens);

const Spend _nothing = (usd: 0, tokens: 0);

Spend _spendOf(Iterable<Turn> turns, PriceBook book) => (
  usd: pythonSum(turns.map((turn) => book.priceOf(turn.model, turn.usage))),
  tokens: [
    for (final turn in turns)
      for (final kind in kWeights.keys) turn.usage[kind] ?? 0,
  ].fold(0, (sum, tokens) => sum + tokens),
);

// The `repr` of the book in Python: both sides then read the same entries.
String _markOf(PriceBook book) {
  final models = [
    for (final MapEntry(:key, value: (:input, :output, :cacheRead))
        in book.models.entries)
      [
        '${pythonReprOf(key)}: Price(input=${pythonFloat(input)}',
        'output=${pythonFloat(output)}',
        'cache_read=${pythonFloat(cacheRead)})',
      ].join(', '),
  ].join(', ');
  final text =
      'PriceBook(models={$models}, default=${pythonReprOf(book.fallback)})';
  return '${sha1.convert(utf8.encode(text))}';
}

Spend _fileSpend(MarkedFile file, PriceBook book, AuditCache cache) {
  final mark = _markOf(book);
  if (cache.load('spend', file, mark) case [final num usd, final int tokens]) {
    return (usd: usd.toDouble(), tokens: tokens);
  }
  final spend = _spendOf(eventsOf(file.path).whereType<Turn>(), book);
  cache.store('spend', file, [spend.usd, spend.tokens], mark);
  return spend;
}

Stream<Spend> _readAll(
  List<MarkedFile> files,
  PriceBook book,
  AuditCache cache,
) => mapAside(
  files,
  (file) => _fileSpend(file, book, cache),
  pool: _pool,
  until: cache.until,
);

/// The transcript at [main] and those of its subagents.
List<String> _filesOf(String main, Map<String, List<String>> subagents) {
  final folder = main.substring(0, main.length - '.jsonl'.length);
  return [main, ...?subagents['$folder/subagents']];
}

/// What each session in [mains] spent in all. [known] has files that the audit
/// already read whole.
Future<Map<String, Spend>> _lifetimes(
  Map<String, String> mains,
  Map<String, FileMark> files,
  Map<String, Spend> known,
  PriceBook book,
  AuditCache cache,
) async {
  final subagents = <String, List<String>>{};
  for (final path in files.keys.where((p) => p.contains('/subagents/'))) {
    (subagents[path.substring(0, path.lastIndexOf('/'))] ??= []).add(path);
  }
  for (final paths in subagents.values) {
    paths.sort(compareByCodePoint);
  }
  final missing = <MarkedFile>[
    for (final main in mains.values)
      for (final path in _filesOf(main, subagents))
        if (!known.containsKey(path)) (path: path, mark: files[path]!),
  ];
  final spent = {...known};
  var at = 0;
  await for (final spend in _readAll(missing, book, cache)) {
    spent[missing[at++].path] = spend;
  }
  return {
    for (final MapEntry(key: id, value: main) in mains.entries)
      id: _filesOf(
        main,
        subagents,
      ).fold(_nothing, (sum, path) => _plus(sum, spent[path]!)),
  };
}

/// The notes with a session, the most expensive first. A session with more
/// notes has an equal part for each.
List<NoteRow> noteRows(
  List<Note> notes,
  Map<String, Link> links,
  Map<String, Spend> spend,
) {
  final usd = <String, double>{};
  final tokens = <String, double>{};
  final sessions = <String, List<String>>{};
  for (final id in links.keys.toList()..sort(compareByCodePoint)) {
    final shared = links[id]!.notes;
    final cost = spend[id] ?? _nothing;
    for (final note in shared) {
      (sessions[note] ??= []).add(id);
      usd[note] = (usd[note] ?? 0) + cost.usd / shared.length;
      tokens[note] = (tokens[note] ?? 0) + cost.tokens / shared.length;
    }
  }
  return sortedBy([
    for (final note in notes)
      if (sessions[note.id] case final found?)
        (
          note: note,
          sessions: found,
          usd: roundTo(usd[note.id]!, 4),
          tokens: roundHalfEven(tokens[note.id]!),
        ),
  ], (a, b) => b.usd.compareTo(a.usd));
}

/// What the notes cost; null without a `BACKLOG.md`. Of [sessions] with their
/// start after [since] the audit read everything.
Future<NoteCosts?> noteCosts(
  Places places,
  PriceBook book,
  Map<String, FileMark> files,
  AuditCache cache, {
  List<AuditSession> sessions = const [],
  double since = double.infinity,
}) async {
  final notes = await notesOf(places, cache);
  if (notes == null) return null;
  final found = await factsOf(files, cache);
  final links = linksOf({
    for (final MapEntry(:key, :value) in found.entries) key: value.facts,
  }, notes);
  final known = {
    for (final session in sessions)
      if (found[session.parentId ?? session.id]?.facts case final facts?
          when facts.start >= since)
        session.path: _spendOf(session.turns, book),
  };
  final mains = {
    for (final id in links.keys.toList()..sort(compareByCodePoint))
      id: found[id]!.path,
  };
  final spend = await _lifetimes(mains, files, known, book, cache);
  return (notes: notes, links: links, rows: noteRows(notes, links, spend));
}

/// How many sessions each rule linked.
Map<String, int> rulesOf(NoteCosts costs) {
  final found = <String, int>{};
  for (final link in costs.links.values) {
    found.count(link.rule);
  }
  return found;
}

/// The numbers of the notes in [window] for a snapshot. Without a linked note
/// that is done there is no `usd_per_note`.
Json noteMetrics(
  NoteCosts costs,
  List<AuditSession> sessions,
  Window window,
  PriceBook book,
) {
  Set<String> ended(String status) => {
    for (final note in costs.notes)
      if (note.status == status && _isIn(note.doneAt, window)) note.id,
  };
  final done = ended('done');
  final closed = done.union(ended('abandoned'));
  final linked = costs.rows.where((row) => done.contains(row.note.id)).length;
  final spent = pythonSum([
    for (final row in costs.rows)
      if (closed.contains(row.note.id)) row.usd,
  ]);
  final usd = <String, double>{};
  for (final session in sessions) {
    final id = session.parentId ?? session.id;
    usd[id] = (usd[id] ?? 0) + _spendOf(session.turns, book).usd;
  }
  final total = pythonSum(usd.values);
  final known = pythonSum([
    for (final MapEntry(:key, :value) in usd.entries)
      if (costs.links.containsKey(key)) value,
  ]);
  return {
    if (linked > 0) 'usd_per_note': roundTo(spent / linked, 2),
    'note_linked_usd_share': total == 0 ? 0.0 : roundTo(known / total, 4),
    'notes_done': done.length,
    'notes_done_linked': linked,
  };
}

bool _isIn(double? stamp, Window window) =>
    stamp != null && isInWindow(stamp, window);

String _titleOf(Note note) {
  final text = note.title.replaceAll('|', r'\|');
  return lengthOf(text) <= _titleLength
      ? text
      : '${firstOf(text, _titleLength - 1)}…';
}

/// The part of the report about the notes that ended in [window].
List<String> noteLines(NoteCosts costs, Json metrics, Window window) {
  final perNote = doubleOf(metrics['usd_per_note']);
  final share = doubleOf(metrics['note_linked_usd_share'])!;
  final rules = rulesOf(costs);
  final ended = costs.rows.where(
    (row) =>
        kClosed.contains(row.note.status) && _isIn(row.note.doneAt, window),
  );
  final cost = perNote == null ? 'n/a' : '\$${fixedWithCommas(perNote, 2)}';
  final linked = metrics['notes_done_linked'];
  return [
    ...['## Cost per todo note', ''],
    '- usd_per_note: $cost (lower is better)',
    '- note_linked_usd_share: ${percentOf(share, 1)}',
    '- notes_done: ${metrics['notes_done']} ($linked with a linked session)',
    [
      '- links by rule:',
      for (final rule in const ['a', 'b', 'c', 'd'])
        '$rule=${rules[rule] ?? 0}',
    ].join(' '),
    '',
    ...tableOf(
      const ['note', 'status', 'done', 'sessions', 'USD', 'tokens'],
      [
        for (final (:note, :sessions, :usd, :tokens) in ended.take(_top))
          [
            _titleOf(note),
            note.status,
            if (note.doneAt case final at? when at != 0) dayOf(at) else '-',
            '${sessions.length}',
            '\$${fixedWithCommas(usd, 2)}',
            commasIn('$tokens'),
          ],
      ],
    ),
  ];
}

/// The [rows] as the board reads them, made at [now].
Json notesJson(List<NoteRow> rows, double now) => {
  'generated': now,
  'notes': [
    for (final (:note, :sessions, :usd, :tokens) in rows)
      {
        'id': note.id,
        'title': note.title,
        'status': note.status,
        'priority': note.priority,
        'done_at': note.doneAt,
        'sessions': sessions,
        'usd': usd,
        'tokens': tokens,
      },
  ],
};
