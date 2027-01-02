/// Finds the answer to a path under `/api/tokens`. Python:
/// `tokens_api/router.py`.
///
///     /api/tokens                       panels, choices of filters, coverage
///     /api/tokens/panel/NAME?FILTERS
///     /api/tokens/session/KEY
///     /api/tokens/items?FILTERS         cost per item, repository and stage
///     /api/tokens/ab
///     /api/tokens/context-file?path=PATH
///     /api/tokens/schema
library;

import 'dart:io';

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/ab.dart';
import 'package:token_store/src/api/context.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/items.dart';
import 'package:token_store/src/api/model_group.dart';
import 'package:token_store/src/api/panels.dart';
import 'package:token_store/src/api/query.dart';
import 'package:token_store/src/api/schema.dart';
import 'package:token_store/src/api/sessions.dart';
import 'package:token_store/src/api/tables.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// The status of HTTP and the JSON object of an answer.
typedef Answer = ({int status, Json body});

const String _prefix = '/api/tokens';

/// The folders that the list of choices has at most.
const int _mostFolders = 40;

Answer _found(Json body) => (status: HttpStatus.ok, body: body);

Answer _missing(String text) =>
    (status: HttpStatus.notFound, body: {'error': text});

/// Answers from one store, which it only reads.
class Router {
  /// The [panels] over the file [store]; the runs are in the folder [board].
  const new({required this.store, required this.board, required this.panels});

  /// The SQLite file.
  final String store;

  /// The folder of the board.
  final String board;

  /// Every panel, in order.
  final List<Panel> panels;

  /// The answer to [path] with the query string [query] at [now], in seconds.
  Answer answer(String path, String query, double now) {
    if (path != _prefix && !path.startsWith('$_prefix/')) {
      return _missing('not a tokens path: $path');
    }
    final Database db;
    try {
      db = sqlite3.open(store, mode: OpenMode.readOnly);
    } on SqliteException {
      return (
        status: HttpStatus.serviceUnavailable,
        body: {
          'error':
              'no token store at $store: run the ingest'
              ' (python3 -m todoimpl.tokens.ingest)',
        },
      );
    }
    try {
      addGroupFunctions(db);
      final steps = path.substring(_prefix.length).split('/');
      return _route(
        db,
        steps.where((step) => step.isNotEmpty).toList(),
        query,
        now,
      );
    } finally {
      db.close();
    }
  }

  Answer _route(Database db, List<String> steps, String query, double now) {
    final head = steps.firstOrNull ?? '';
    final rest = unquote(steps.skip(1).join('/'));
    if (head == 'panel') return _panel(db, rest, query, now);
    final found = switch (head) {
      '' => _found(_index(db)),
      'session' => switch (sessionDetail(db, rest)) {
        null => _missing('no such session: $rest'),
        final body => _found(body),
      },
      'items' => _items(db, Filters.read(db, query, now)),
      'ab' => _found(abPayload(db)),
      'context-file' => switch (contextFile(
        db,
        parseQuery(query)['path']?.first ?? '',
      )) {
        null => _missing('not a listed context file'),
        final body => _found(body),
      },
      'schema' => _found(schema(db, panels, now)),
      _ => _missing('no such tokens endpoint: $head'),
    };
    return found.status != HttpStatus.ok || head == 'schema'
        ? found
        : _found(applyTables(found.body, query));
  }

  Answer _panel(Database db, String name, String query, double now) {
    final panel = panels.where((one) => one.name == name).firstOrNull;
    if (panel == null) return _missing('no such panel: $name');
    final filters = Filters.read(db, query, now);
    final body = {'filters': filters.json, ...panel.build(db, filters)};
    return _found(applyTables(body, query, panel.tables));
  }

  Answer _items(Database db, Filters filters) =>
      _found({'filters': filters.json, ...items(db, filters, board)});

  /// What the page needs before it asks for a panel.
  Json _index(Database db) {
    final folders = db.select(
      'SELECT cwd FROM session_summary WHERE cwd IS NOT NULL'
      ' GROUP BY cwd ORDER BY SUM(usd) DESC LIMIT ?',
      [_mostFolders],
    );
    final groups = {
      for (final row in db.select('SELECT DISTINCT model FROM turns'))
        if (row['model'] case final String model when !model.startsWith('<'))
          groupOf(model),
    };
    return {
      'panels': [
        for (final panel in panels) {'name': panel.name, 'title': panel.title},
      ],
      'options': {
        'cwds': [for (final row in folders) row['cwd']],
        'models': sortedBy(groups, (a, b) {
          final found = groupRank(a) - groupRank(b);
          return found != 0 ? found : compareByCodePoint(a, b);
        }),
      },
      'coverage': _coverage(db),
      'ab_banner': abBanner(db),
      'snapshot_metrics': {
        for (final row in db.select('SELECT name, metrics FROM snapshots'))
          row['name'] as String: pythonJsonDecode(textOr(row['metrics'], '{}')),
      },
      'store': store,
    };
  }

  /// How far back each kind of data reaches.
  static Json _coverage(Database db) {
    String? first(String table) =>
        db.select('SELECT MIN(day) FROM $table').single.columnAt(0) as String?;
    final detail = db.select('SELECT MIN(ts), MAX(ts) FROM turns').single;
    String? day(int column) => switch (detail.columnAt(column)) {
      final num stamp when stamp != 0 => dayOf(stamp.toDouble()),
      _ => null,
    };
    final whole = first('aggregate_sessions');
    final starts = [
      for (final one in [whole, first('prompt_activity'), day(0)])
        if (one != null && one.isNotEmpty) one,
    ]..sort(compareByCodePoint);
    return {
      'detail_from': day(0),
      'detail_to': day(1),
      'aggregate_from': whole,
      'any_from': starts.firstOrNull,
      'refreshed_at': double.parse(textOr(metaOf(db, 'refreshed_at'), '0')),
      'snapshots': [
        for (final row in db.select('SELECT name FROM snapshots ORDER BY name'))
          row['name'],
      ],
    };
  }
}
