/// The newest rows of the store as they are. Python: `tokens_api/export.py`.
library;

import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/captions.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/record.dart';

const int _most = 200000;

const String _turns =
    'SELECT t.ts, t.key, t.cwd, t.model, t.usd, t.context, t.input,'
    ' t.cache_write, t.cache_read, t.output, d.latency_s, d.out_think'
    ' FROM turns t LEFT JOIN turn_detail d ON d.key = t.key AND d.ts = t.ts'
    ' WHERE t.ts BETWEEN ? AND ?'
    " AND (? = '' OR t.cwd = ? OR t.cwd LIKE ? || '/%')"
    " AND (? = '' OR model_group(t.model) = ?) AND (? = -1 OR t.is_sub = ?)"
    ' ORDER BY t.ts DESC LIMIT ?';
const String _calls =
    'SELECT ts, key, cwd, model, name, family, target, result_tokens,'
    ' error_kind, create_usd, carry_usd, carry_calls FROM calls'
    ' WHERE$kTurnsClause ORDER BY ts DESC LIMIT ?';
const String _marks =
    'SELECT ts, key, cwd, model, kind, name, detail, count, tokens,'
    ' duration_ms, retry_usd, create_usd, carry_usd FROM marks'
    ' WHERE$kTurnsClause ORDER BY ts DESC LIMIT ?';

/// The panel.
Json export(Database db, Filters filters) => {
  'caption': kExport,
  for (final (name, statement) in const [
    ('turns', _turns),
    ('calls', _calls),
    ('marks', _marks),
  ])
    name: <Json>[
      for (final row in db.select(statement, [...filters.values, _most]))
        {...row},
    ],
};
