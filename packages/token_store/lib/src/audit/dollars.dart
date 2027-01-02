/// The sessions in dollars: by model, by subagent, by the place of a call.
/// Python: `tokens/audit/breakdown.py`.
///
/// A line of the ledger names a key of [Dollars.metrics]: with another name an
/// old line has nothing to compare with.
library;

import 'dart:math';

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/audit/axes.dart';
import 'package:token_store/src/audit/model.dart';
import 'package:token_store/src/audit/table.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/prices.dart';
import 'package:token_store/src/record.dart';

/// A call with a larger context is over budget; the gate of a session stops
/// there.
const int kContextBudget = 300000;

const int _day = 86400;
const int _top = 12;
const List<int> _places = [100, 200, 400, 600, 1000];

String _money(double value) => '\$${fixedWithCommas(value, 2)}';

typedef _Bucket = ({int low, int? high});

_Bucket _bucketOf(int index) {
  var low = 1;
  for (final high in _places) {
    if (index <= high) return (low: low, high: high);
    low = high + 1;
  }
  return (low: low, high: null);
}

double _share(num part, num whole) => whole == 0 ? 0 : roundTo(part / whole, 4);

/// The [sum] of each of [count]; 0 without one.
double _each(double sum, num count, int places) =>
    count == 0 ? 0 : roundTo(sum / count, places);

/// Everything that one pass over the sessions prices.
class Dollars {
  /// Prices the [sessions] with the [book]. The user lives in [home]; [cheap]
  /// is the model that a mechanical subagent could have.
  new(
    Iterable<AuditSession> sessions,
    this._book, {
    required this._home,
    required this._cheap,
  }) {
    sessions.forEach(_add);
  }

  final PriceBook _book;
  final String _home;
  final String _cheap;

  /// The calls of the main conversations.
  final Tally main = Tally();

  /// The calls of subagents.
  final Tally subagents = Tally();

  /// The calls over [kContextBudget].
  final Tally overBudget = Tally();

  /// The first date; 0 without one.
  double earliest = 0;

  /// The last date; 0 without one.
  double latest = 0;

  int _commits = 0;
  double _atHome = 0;
  double _opusSubagents = 0;
  double _opusAsCheap = 0;
  final Map<String, double> _byModel = {};
  final Map<String, double> _byType = {};
  final Map<String, double> _byTask = {};
  final Map<_Bucket, Tally> _buckets = {};

  /// The dollars of all calls.
  double get total => main.total + subagents.total;

  /// All calls.
  int get calls => main.count + subagents.count;

  /// The days between the first and the last call, a minute at least.
  double get days => max(latest - earliest, 60) / _day;

  void _add(AuditSession session) {
    _commits += session.calls.where((call) => call.isCommit).length;
    for (final (at, turn) in session.turns.indexed) {
      final cost = _book.priceOf(turn.model, turn.usage);
      if (turn.ts != 0) {
        earliest = min(earliest == 0 ? turn.ts : earliest, turn.ts);
        latest = max(latest, turn.ts);
      }
      _plus(_byModel, turn.model, cost);
      if (turn.context > kContextBudget) overBudget.add(cost);
      if (session.cwd == _home) _atHome += cost;
      if (session.parentId == null) {
        main.add(cost);
        (_buckets[_bucketOf(at + 1)] ??= Tally()).add(cost);
      } else {
        _addSubagent(session, turn, cost);
      }
    }
  }

  void _addSubagent(AuditSession session, Turn turn, double cost) {
    subagents.add(cost);
    _plus(_byType, textOr(session.agentType, 'unknown'), cost);
    _plus(_byTask, textOr(session.description, '?'), cost);
    if (!turn.model.contains('opus')) return;
    _opusSubagents += cost;
    _opusAsCheap += _book.priceOf(_cheap, turn.usage);
  }

  static void _plus(Map<String, double> sums, String key, double cost) =>
      sums[key] = (sums[key] ?? 0) + cost;

  /// The numbers that a snapshot keeps.
  Json get metrics => {
    'usd_total': roundTo(total, 2),
    'usd_per_day': roundTo(total / days, 2),
    'usd_per_call': _each(total, calls, 5),
    'calls': calls,
    'calls_per_day': roundTo(calls / days, 1),
    'commits': _commits,
    'usd_per_commit': _each(total, _commits, 2),
    'subagent_usd_share': _share(subagents.total, total),
    'subagent_opus_usd_share': _share(_opusSubagents, subagents.total),
    'opus_usd_share': _share(
      pythonSum([
        for (final MapEntry(key: model, value: cost) in _byModel.entries)
          if (model.contains('opus')) cost,
      ]),
      total,
    ),
    'home_cwd_usd_share': _share(_atHome, total),
    'over_budget_call_share': _share(overBudget.count, calls),
    'over_budget_usd_share': _share(overBudget.total, total),
    'subagent_sonnet_saving_usd': roundTo(_opusSubagents - _opusAsCheap, 2),
  };

  List<String> _table(Map<String, double> sums) => tableOf(
    const ['item', 'USD', 'share'],
    [
      for (final MapEntry(:key, :value) in sortedBy(
        sums.entries,
        (a, b) => b.value.compareTo(a.value),
      ).take(_top))
        [key, _money(value), percentOf(_share(value, total), 1)],
    ],
  );

  /// The part of the report that shows dollars.
  List<String> render() {
    final buckets = sortedBy(_buckets.entries, (a, b) => a.key.low - b.key.low);
    final sum = [
      '**${_money(total)}** over ${fixedWithCommas(days, 1)} days of records',
      '(${commasIn('$calls')} API calls; main ${_money(main.total)},',
      'subagents ${_money(subagents.total)}).',
    ].join(' ');
    final over = [
      'Calls with context over ${commasIn('$kContextBudget')} tokens:',
      '${commasIn('${overBudget.count}')} carrying',
      '${percentOf(_share(overBudget.total, total), 1)} of spend.',
    ].join(' ');
    return [
      '## Dollar view (list prices, deduplicated per API message)',
      ...['', sum, over],
      ...['', '### By model', '', ..._table(_byModel)],
      ...['', '### Subagents by type', '', ..._table(_byType)],
      ...['', '### Costliest subagent tasks', '', ..._table(_byTask)],
      ...['', '### Cost per call by position in session (main only)', ''],
      ...tableOf(
        const ['calls', 'USD per call', 'calls'],
        [
          for (final MapEntry(key: (:low, :high), value: tally) in buckets)
            [
              if (high == null) '$low+' else '$low-$high',
              '\$${pythonFixed(tally.total / tally.count, 4)}',
              commasIn('${tally.count}'),
            ],
        ],
      ),
    ];
  }
}
