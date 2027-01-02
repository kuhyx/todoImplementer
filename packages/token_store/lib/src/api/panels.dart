/// Every panel of the usage page, in its order. Python: `registry.py` and the
/// `@panel` lines of `tokens_api`.
library;

import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/ab.dart';
import 'package:token_store/src/api/anomalies.dart';
import 'package:token_store/src/api/carry.dart';
import 'package:token_store/src/api/context.dart';
import 'package:token_store/src/api/context_growth.dart';
import 'package:token_store/src/api/efficiency.dart';
import 'package:token_store/src/api/errors.dart';
import 'package:token_store/src/api/estimator.dart';
import 'package:token_store/src/api/export.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/hooks.dart';
import 'package:token_store/src/api/latency.dart';
import 'package:token_store/src/api/levers.dart';
import 'package:token_store/src/api/output.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/api/prefix.dart';
import 'package:token_store/src/api/prompt_habits.dart';
import 'package:token_store/src/api/prompts.dart';
import 'package:token_store/src/api/session_stats.dart';
import 'package:token_store/src/api/sessions.dart';
import 'package:token_store/src/api/spend_more.dart';
import 'package:token_store/src/api/subagents.dart';
import 'package:token_store/src/api/tables.dart';
import 'package:token_store/src/api/token_classes.dart';
import 'package:token_store/src/api/tools.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/prices.dart';
import 'package:token_store/src/record.dart';

/// Makes the answer of a panel.
typedef PanelBuild = Json Function(Database db, Filters filters);

/// One panel: its name in the path, its title, and what its tables show when
/// the query does not say.
typedef Panel = ({
  String name,
  String title,
  PanelBuild build,
  TableDefaults tables,
});

/// The rows that a table shows when the query names no limit.
const int _top = 25;

TableDefaults _limits(int limit, List<String> tables) => {
  for (final table in tables) table: {'limit': '$limit'},
};

/// The panels for the user of [home], with the files of the server in [data].
///
/// [home] starts with [root], the folder that stands for `/` in a test.
List<Panel> allPanels({
  required String home,
  required String data,
  String root = '',
}) {
  final priceFile = '$data/tokens/prices.json';
  final book = PriceBook.load(priceFile);
  final source = readObject(priceFile)!['_source']! as String;
  final limits = readObject('$data/tokens_api/context_limits.json')!;
  final plain = home.substring(root.length);
  Panel panel(
    String name,
    String title,
    PanelBuild build, {
    List<String> top = const [],
    List<String> whole = const [],
    TableDefaults more = const {},
  }) => (
    name: name,
    title: title,
    build: build,
    tables: {..._limits(_top, top), ..._limits(0, whole), ...more},
  );
  return [
    panel('overview', 'Spend', (db, filters) => overview(db, filters, plain)),
    panel(
      'sessions',
      'Sessions',
      sessions,
      more: _limits(kShownSessions, ['sessions']),
    ),
    panel(
      'efficiency',
      'Efficiency',
      (db, filters) => efficiency(db, filters, home),
    ),
    panel('ab', 'A/B: judgment subagents', ab),
    panel('levers', 'Levers', (db, filters) => levers(db, filters, plain)),
    panel(
      'context',
      'Context files',
      (db, filters) => contextFiles(db, filters, limits),
    ),
    panel(
      'carry',
      'Carry cost',
      carry,
      top: [
        ...['families', 'mcp', 'skills', 'context_reads', 'web', 'images'],
        ...['rereads', 'hooks', 'attachments', 'pasted_images'],
      ],
    ),
    panel(
      'hooks',
      'Hooks',
      (db, filters) => hooks(db, filters, home),
      top: ['hooks', 'stop_bounces', 'budget'],
    ),
    panel('prefix', 'Standing prefix', prefix, top: ['surfaces', 'prunes']),
    panel(
      'token_classes',
      'Token classes & cache',
      (db, filters) => tokenClasses(db, filters, book, source),
      top: ['waste', 'compactions'],
    ),
    panel(
      'context_growth',
      'Context size',
      contextGrowth,
      top: ['crossings', 'handoffs'],
    ),
    panel(
      'tools',
      'Tools',
      tools,
      top: ['tools', 'families', 'loops', 'time_cap'],
      whole: ['batching'],
    ),
    panel(
      'spend_more',
      'Spend breakdown',
      spendMore,
      more: {
        ..._limits(0, ['months']),
        ..._limits(_top, ['by_model', 'by_cwd', 'heatmap']),
        'blocks': {'limit': '$_top', 'sort': '-usd'},
        ..._limits(0, ['block_daily', 'rate_limits', 'cumulative']),
      },
    ),
    panel(
      'subagents',
      'Subagents',
      (db, filters) => subagents(db, filters, home),
      top: [
        ...['by_type', 'by_model', 'by_description', 'worktree'],
        ...['routing.ab', 'routing.ab_build'],
      ],
    ),
    panel(
      'session_stats',
      'Session stats',
      sessionStats,
      whole: ['daily', 'position'],
    ),
    panel('latency', 'Latency', latency, top: ['tools', 'models']),
    panel(
      'output',
      'Output',
      (db, filters) => output(db, filters, book),
      top: ['longest'],
    ),
    panel('prompts', 'Cost per prompt', prompts, top: ['prompts']),
    panel(
      'estimator',
      'Task-size estimator',
      estimator,
      top: ['sessions', 'events'],
    ),
    panel(
      'anomalies',
      'Anomalies',
      anomalies,
      top: ['spikes', 'expensive', 'loops', 'categories', 'category_totals'],
    ),
    panel(
      'errors',
      'Errors',
      errors,
      top: [
        ...['api_error_types', 'api_errors', 'error_kinds', 'error_tools'],
        'recent',
      ],
    ),
    panel(
      'prompt_habits',
      'Prompt habits',
      (db, filters) => promptHabits(db, filters, plain),
      top: ['sessions'],
      whole: ['length_buckets', 'prefixes'],
    ),
    panel(
      'export',
      'Raw rows (export)',
      export,
      more: _limits(100, ['turns', 'calls', 'marks']),
    ),
  ];
}
