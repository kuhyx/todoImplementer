/// `/api/tokens/schema`: what this API answers, in words, with the columns that
/// each panel really sends. Python: `tokens_api/schema.py`.
library;

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/panels.dart';
import 'package:token_store/src/api/tables.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

const Json _filters = {
  'from': 'first local day, YYYY-MM-DD (default: 30 days before `to`)',
  'to': 'last local day, YYYY-MM-DD (default: now)',
  'window': 'a token_audit snapshot name: use its exact window instead',
  'cwd': 'repo/cwd prefix: that directory and everything under it',
  'model': 'exact model id',
  'scope': 'all | main | sub (main sessions or subagents only)',
};

const Json _tables = {
  't.<table>.q': 'case-insensitive text search over every scalar column',
  't.<table>.f.<column>':
      'column filter: ~text (contains) | lo..hi (numeric, either end optional)'
      ' | =a|b (one of)',
  't.<table>.sort':
      "comma-separated columns, '-' prefix = descending; nulls last",
  't.<table>.limit': 'at most n rows; 0 = all',
};

const Json _endpoints = {
  'GET /api/tokens': 'panel list, filter options, data coverage, A/B banner',
  'GET /api/tokens/panel/<name>':
      'one panel under the filters and table params',
  'GET /api/tokens/session/<key>':
      'one session: prompts, prompts.tools, prompts.subagents, unattributed,'
      ' stream (per call), classes',
  'GET /api/tokens/context-file?path=<path>': 'one listed context file',
  'GET /api/tokens/ab': 'A/B judgment-agent payload (the tray reads this)',
  'GET /api/tokens/schema': 'this document',
};

Json _about(Database db, Filters filters, Panel panel) {
  final answer = applyTables(panel.build(db, filters), '', panel.tables);
  final tables = answer['_tables']! as Json;
  return {
    'title': panel.title,
    'default_table_params': panel.tables,
    'tables': {
      for (final MapEntry(:key, :value) in tables.entries)
        key: {
          for (final column in ((value! as Json)['columns']! as Json).entries)
            column.key: (column.value! as Json)['kind'],
        },
    },
  };
}

/// The whole description, with the tables that [panels] have at [now].
Json schema(Database db, List<Panel> panels, double now) {
  final filters = Filters.read(db, '', now);
  return {
    'name': 'control-panel /api/tokens',
    'read_only': true,
    'units': {
      'usd': 'API list-price dollars (not the subscription bill)',
      'tokens': 'estimated where not billed: 4 chars/token, ~2.6k per image',
      '*_s': 'seconds',
      '*_share': 'fraction 0..1',
      'ts': 'unix seconds',
    },
    'endpoints': _endpoints,
    'filters': _filters,
    'table_params': _tables,
    'response_extras': {
      '_tables': 'per table: total, matched, shown, columns{kind, values}',
    },
    'panels': {
      for (final panel in sortedBy(
        panels,
        (a, b) => compareByCodePoint(a.name, b.name),
      ))
        panel.name: _about(db, filters, panel),
    },
  };
}
