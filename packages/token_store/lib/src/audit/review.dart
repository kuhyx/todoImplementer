/// What changed since the last audit: the numbers then and now, and what each
/// applied lever did. Python: `tokens/audit/review.py`.
library;

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/audit/axes.dart';
import 'package:token_store/src/audit/surfaces.dart';
import 'package:token_store/src/audit/table.dart';
import 'package:token_store/src/history.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// Older snapshots counted each call about twice and had no subagents.
const int kSnapshotVersion = 2;

// All are rates: windows differ in length, so their sums say nothing.
const List<String> _compared = [
  ...['usd_per_commit', 'usd_per_note', 'usd_per_day', 'usd_per_call'],
  ...['calls_per_day', 'subagent_usd_share', 'over_budget_usd_share'],
  ...['home_cwd_usd_share', 'batching_calls_per_msg', 'bash_tokens_per_day'],
  ...['bash_big_result_share', 'standing_tokens_est'],
];

/// The numbers that come from the tokens and not from the dollars, over [days].
Json tokenMetrics(Axes axes, List<Surface> surfaces, double days) {
  final calls = axes.toolCalls['Bash'] ?? 0;
  final tokens = axes.toolTokens['Bash'] ?? 0;
  final whole = axes.totals.weightedTokens;
  double part(num of, num all, int places) =>
      all == 0 ? 0 : roundTo(of / all, places);
  return {
    'batching_calls_per_msg': roundTo(axes.batching.perMessage, 3),
    'bash_tokens_per_call': part(tokens, calls, 1),
    'bash_tokens_per_day': part(tokens, days, 1),
    'bash_big_result_share': part(axes.bigTokens['Bash'] ?? 0, tokens, 4),
    'image_usd_share': part(axes.imageCost, whole, 4),
    'standing_tokens_est': surfaces.fold<int>(0, (sum, it) => sum + it.tokens),
  };
}

/// The numbers of the snapshot [before]; null when it cannot be compared.
Json? comparable(Json? before) =>
    before != null && (doubleOf(before['v']) ?? 1) >= kSnapshotVersion
    ? objectOf(before['metrics']) ?? const {}
    : null;

String _plain(num value) =>
    commasIn(value is double ? pythonFloat(value) : '$value');

String _change(num old, num now) {
  if (old == 0) return 'n/a';
  final change = (now - old) / old;
  return '${change.isNegative ? '' : '+'}${percentOf(change, 1)}';
}

List<String> _comparison(Json now, Json? before) => before == null
    ? [
        [
          '_No comparable previous snapshot (pre-2026-10-04 reports counted',
          'every API call ~1.9x and omitted subagents; do not compare against',
          'them). The next run will show deltas._',
        ].join(' '),
      ]
    : tableOf(
        const ['metric', 'previous', 'now', 'change'],
        [
          for (final key in _compared)
            if ((before[key], now[key]) case (final num old, final num value))
              [key, _plain(old), _plain(value), _change(old, value)],
        ],
      );

List<String> _ledger(List<Json> ledger, Json metrics) {
  if (ledger.isEmpty) return const ['_Ledger empty: nothing applied yet._'];
  String cell(double? value) => value == null ? '-' : pythonFloat(value);
  return tableOf(
    const [
      ...['date-applied lever', 'metric', 'baseline', 'predicted', 'now'],
      ...['outcome', 'note'],
    ],
    [
      for (final entry in ledger)
        if (scoreOf(entry, metrics) case final it)
          [
            ...[it.lever, it.metric, _plain(it.baseline ?? 0)],
            ...[cell(it.predicted), cell(it.actual)],
            ...['**${it.outcome}**', it.note],
          ],
    ],
  );
}

/// The [metrics] against those of the snapshot [before], and the [ledger].
List<String> reviewLines(Json metrics, Json? before, List<Json> ledger) => [
  ...['## Since the previous analysis', ''],
  ..._comparison(metrics, comparable(before)),
  ...['', '## What helped (ledger)', ''],
  ..._ledger(ledger, metrics),
];
