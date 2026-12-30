/// Work views: per todo item, efficiency, autonomy.
library;

import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/model/usage/columns.dart';
import 'package:todo_implementer/model/usage/format.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/usage/blocks.dart';
import 'package:todo_implementer/ui/usage/views/load.dart';

List<UsageColumn> _cost(String key, String label) => [
  Col.text(key, label),
  Col.money('usd', 'USD'),
  Col.count('calls', 'Calls'),
  Col.count('sessions', 'Sessions'),
];

/// Cost per todo item, repo and stage.
Future<List<UsageBlock>> itemsView(ViewContext c, String _) async {
  final query = Uri(queryParameters: c.filters.query()).query;
  final d = await fetch(c, '/items', query);
  final items = objs(d, 'items');
  final repos = objs(d, 'repos');
  final stages = objs(d, 'stages');
  final compare = objOr(d, 'compare') ?? const <String, dynamic>{};
  List<(String, num)> pairs(List<Json> rows, String k) => [
    for (final r in rows) (str(r, k), numOf(r, 'usd')),
  ];
  return [
    TilesBlock([
      UsageTile(Icons.attach_money, 'Spend', usd(numOf(d, 'total_usd'))),
      UsageTile(
        Icons.checklist,
        'Items',
        '${items.map((r) => r['item']).toSet().length}',
      ),
      UsageTile(Icons.source_outlined, 'Repos', '${repos.length}'),
      UsageTile(
        Icons.inventory_2_outlined,
        r'$/part',
        usd(numOf(compare, 'usd_per_part')),
      ),
      UsageTile(
        Icons.person_outline,
        r'Manual $/session',
        usd(numOf(compare, 'usd_per_session')),
      ),
      UsageTile(
        Icons.today_outlined,
        r'Manual $/day',
        usd(numOf(compare, 'usd_per_day')),
      ),
    ]),
    TableBlock(
      id: 'shipped',
      semantics: 'Cost per shipped part',
      icon: Icons.inventory_2_outlined,
      rows: objs(d, 'shipped'),
      columns: [
        Col.text('part', 'Part'),
        Col.tag('repo', 'Repo'),
        Col.count('cycle', 'Cycle'),
        Col.text('at', 'Shipped'),
        Col.count('parts', 'Parts'),
        Col.count('sessions', 'Sessions'),
        Col.money('cycle_usd', 'Cycle USD'),
        Col.money('usd', 'USD'),
      ],
    ),
    TableBlock(
      id: 'manual',
      semantics: 'Manual cost per day',
      icon: Icons.today_outlined,
      rows: objs(d, 'manual'),
      columns: [
        Col.text('day', 'Day'),
        Col.count('sessions', 'Sessions'),
        Col.count('calls', 'Calls'),
        Col.money('usd', 'USD'),
        Col.money('mean_usd', r'$/session'),
      ],
    ),
    rank(r'$/repo', Icons.source_outlined, pairs(repos, 'repo'), usd),
    rank(
      r'$/stage',
      Icons.stairs_outlined,
      pairs(stages, 'stage'),
      usd,
      color: 1,
    ),
    TableBlock(
      id: 'items',
      semantics: 'Cost per item',
      icon: Icons.checklist,
      rows: items,
      columns: [
        Col.text('item', 'Item'),
        Col.money('usd', 'USD'),
        Col.tag('repo', 'Repo'),
        Col.tag('stage', 'Stage'),
        Col.count('calls', 'Calls'),
        Col.count('sessions', 'Sessions'),
      ],
    ),
    TableBlock(
      id: 'repos',
      semantics: 'Per repo',
      icon: Icons.source_outlined,
      rows: repos,
      columns: _cost('repo', 'Repo'),
    ),
    TableBlock(
      id: 'stages',
      semantics: 'Per stage',
      icon: Icons.stairs_outlined,
      rows: stages,
      columns: _cost('stage', 'Stage'),
    ),
  ];
}

const _efficiency = <(String, String, IconData)>[
  ('done', r'$/session', Icons.task_alt),
  ('commits', r'$/commit', Icons.commit),
  ('estimate', r'$/call', Icons.calculate_outlined),
  ('notes_weekly', 'Notes/week', Icons.date_range),
  ('notes', r'$/note', Icons.sticky_note_2_outlined),
];

/// Spend per finished session, commit, estimate and note.
Future<List<UsageBlock>> efficiencyView(ViewContext c, String _) async {
  final d = await panel(c, 'efficiency', [
    'done',
    'commits',
    'estimate',
    'notes',
    'notes_weekly',
  ]);
  return [
    for (final (id, name, icon) in _efficiency)
      TableBlock(
        id: id,
        semantics: name,
        icon: icon,
        rows: objs(d, id),
        columns: inferColumns(objs(d, id)),
      ),
  ];
}

/// Green on the right side of the target, grey with no value
/// (`view-autonomy.ts` `levelOf`).
Level levelOf(Json metric) {
  final v = metric['value'];
  if (v is! num) return Level.grey;
  final target = numOf(metric, 'target');
  final up = str(metric, 'direction') == 'up';
  return (up ? v >= target : v <= target) ? Level.green : Level.red;
}

String _pct(num v) => '${plain(v)}%';

UsageTile _metric(IconData icon, String name, Json m, String Function(num) f) {
  final v = m['value'];
  return UsageTile(
    icon,
    name,
    v is num ? f(v) : dash,
    level: levelOf(m),
    target: f(numOf(m, 'target')),
    higherIsBetter: str(m, 'direction') == 'up',
  );
}

const _autonomy = <(String, String, IconData)>[
  ('done_unassisted', 'Unassisted', Icons.task_alt),
  ('permission_asks', 'Permissions', Icons.lock_open_outlined),
  ('questions_asked', 'Questions', Icons.help_outline),
  ('criteria_failed', 'Failures', Icons.rule),
];

/// How much of the work ran without kuhy, from the `usage` node.
Future<List<UsageBlock>> autonomyView(ViewContext c, String _) async {
  final a = switch (await c.relay.freshUsage()) {
    RelayOk(:final data) => objOr(data, 'autonomy') ?? const {},
    final RelayFailed f => throw UsageFailure(f),
  };
  String Function(num) fmtOf(String k) => k == 'done_unassisted' ? _pct : plain;
  final done = objOr(a, 'done_unassisted') ?? const {};
  return [
    TilesBlock([
      for (final (k, name, icon) in _autonomy)
        _metric(icon, name, objOr(a, k) ?? const {}, fmtOf(k)),
      UsageTile(Icons.done_all, 'Finished', plain(at(done, 'finished'))),
      UsageTile(Icons.style_outlined, 'Cards', compact(at(a, 'cards'))),
      UsageTile(Icons.restore, 'Rebuilt', compact(at(a, 'backfilled'))),
    ]),
    for (final (i, (k, name, icon)) in _autonomy.indexed)
      _weekly(name, icon, objOr(a, k) ?? const {}, fmtOf(k), i),
  ];
}

ChartBlock _weekly(
  String name,
  IconData icon,
  Json m,
  String Function(num) f,
  int color,
) {
  final weeks = objs(m, 'weekly');
  return chart(
    ChartKind.bar,
    '$name/week',
    icon,
    [for (final w in weeks) dayLabel(str(w, 'week'))],
    [for (final w in weeks) at(w, 'value')],
    f,
    color: color,
  );
}
