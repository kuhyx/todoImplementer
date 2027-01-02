/// What each kind of token costs, and the cache writes that nothing read.
/// Python: `tokens_api/token_classes.py`, `token_classes_waste.py`.
library;

import 'dart:math';

import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/captions.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/api/rows.dart';
import 'package:token_store/src/prices.dart';
import 'package:token_store/src/record.dart';

const List<String> _classes = [
  'input', 'cw_5m', 'cw_1h', 'unsplit', 'cache_read', 'output', //
];

/// The cache holds what was written for so many seconds.
const double _kept = 3600;

/// What [tokens] cost at [rate] dollars for a million.
double usdOf(num tokens, double rate) => tokens * rate / kPerMillion;

class _Bucket {
  int wastedCalls = 0;
  int wastedTokens = 0;
  double wastedUsd = 0;
  int coldStarts = 0;
  double coldStartUsd = 0;

  Json get json => {
    'wasted_calls': wastedCalls,
    'wasted_tokens': wastedTokens,
    'wasted_usd': wastedUsd,
    'cold_starts': coldStarts,
    'cold_start_usd': coldStartUsd,
  };
}

typedef _Call = ({
  String key,
  double at,
  String day,
  String model,
  int write,
  int read,
  double usd,
});

class _Waste {
  final Map<String, _Bucket> keys = {};
  final Map<String, _Bucket> days = {};
  int pending = 0;

  /// [lost] is what the write cost when nothing read it, else null.
  void add(_Call call, double? lost) {
    for (final bucket in [
      keys[call.key] ??= _Bucket(),
      days[call.day] ??= _Bucket(),
    ]) {
      if (call.read == 0) {
        bucket
          ..coldStarts += 1
          ..coldStartUsd += call.usd;
      }
      if (lost != null) {
        bucket
          ..wastedCalls += 1
          ..wastedTokens += call.write
          ..wastedUsd += lost;
      }
    }
  }

  List<Json> get rows => falling(
    [
      for (final MapEntry(:key, :value) in keys.entries)
        {'key': key, ...value.json},
    ],
    const ['wasted_usd', 'cold_start_usd'],
  );

  Json get totals {
    final found = [for (final bucket in keys.values) bucket.json];
    return {
      'waste_tokens': countOf(found, 'wasted_tokens'),
      'waste_usd': amountOf(found, 'wasted_usd'),
      'pending_tokens': pending,
      'cold_starts': countOf(found, 'cold_starts'),
      'cold_start_usd': amountOf(found, 'cold_start_usd'),
    };
  }
}

_Waste _wasteOf(Database db, Filters filters, PriceBook book) {
  final splits = <(String, double), (int, int)>{
    for (final row in db.select(
      'SELECT key, ts, cw_1h, cw_5m FROM turn_detail WHERE$kTurnsClause',
      filters.values,
    ))
      (row['key'] as String, (row['ts'] as num).toDouble()): (
        row['cw_1h'] as int,
        row['cw_5m'] as int,
      ),
  };
  final calls = <_Call>[
    for (final row in db.select(
      'SELECT key, ts, day, model, cache_write, cache_read, usd FROM turns'
      ' WHERE$kTurnsClause ORDER BY key, ts',
      filters.values,
    ))
      (
        key: row['key'] as String,
        at: (row['ts'] as num).toDouble(),
        day: row['day'] as String,
        model: row['model'] as String,
        write: row['cache_write'] as int,
        read: row['cache_read'] as int,
        usd: (row['usd'] as num).toDouble(),
      ),
  ];
  final out = _Waste();
  for (final (index, call) in calls.indexed) {
    if (call.write <= 0) continue;
    final next = index + 1 < calls.length ? calls[index + 1] : null;
    final isLast = next == null || next.key != call.key;
    final isPending = isLast && call.at > filters.until - _kept;
    final isRead = !isLast && next.at - call.at <= _kept;
    if (isPending) out.pending += call.write;
    final (hour, five) = splits[(call.key, call.at)] ?? (0, 0);
    final input = book.forModel(call.model).input;
    final unsplit = max(0, call.write - hour - five);
    out.add(
      call,
      isPending || isRead
          ? null
          : usdOf(hour, input * kWrite1h) +
                usdOf(five + unsplit, input * kWrite5m),
    );
  }
  return out;
}

List<Json> _compactions(Database db, Filters filters, PriceBook book) =>
    falling(
      [
        for (final row in db.select(
          'SELECT ts, key, model, name, count, tokens, extra, duration_ms'
          " FROM marks WHERE kind = 'compaction' AND$kTurnsClause",
          filters.values,
        ))
          {
            'ts': row['ts'],
            'key': row['key'],
            'model': row['model'],
            'trigger': row['name'],
            'count': row['count'],
            'pre_tokens': row['tokens'],
            'post_tokens': row['extra'],
            'duration_s': (row['duration_ms'] as num? ?? 0) / 1000,
            'est_usd':
                usdOf(
                  row['tokens'] as num,
                  book.forModel(row['model'] as String).cacheRead,
                ) +
                usdOf(
                  row['extra'] as num,
                  book.forModel(row['model'] as String).output,
                ),
          },
      ],
      const ['est_usd'],
    );

typedef _Day = ({Map<String, int> tokens, Map<String, double> usd});

/// The tokens and dollars of each day by kind; the dollars that the store has
/// for the calls are under `spend`.
Map<String, _Day> _days(Database db, Filters filters, PriceBook book) {
  final splits = <(Object?, Object?), (int, int)>{
    for (final row in db.select(
      'SELECT day, model, SUM(cw_5m), SUM(cw_1h) FROM turn_detail'
      ' WHERE$kTurnsClause GROUP BY day, model',
      filters.values,
    ))
      (row['day'], row['model']): (
        row.columnAt(2) as int,
        row.columnAt(3) as int,
      ),
  };
  final out = <String, _Day>{};
  for (final row in db.select(
    'SELECT day, model, SUM(input), SUM(cache_write), SUM(cache_read),'
    ' SUM(output), SUM(usd) FROM turns WHERE$kTurnsClause GROUP BY day, model',
    filters.values,
  )) {
    final [day as String, model as String, ...counts, spent] = row.values;
    final [input, write, read, output] = counts.cast<int>();
    final (five, hour) = splits[(day, model)] ?? (0, 0);
    final price = book.forModel(model);
    final (:tokens, :usd) = out[day] ??= (tokens: {}, usd: {});
    for (final (name, count, rate) in [
      ('input', input, price.input),
      ('cw_5m', five, price.input * kWrite5m),
      ('cw_1h', hour, price.input * kWrite1h),
      ('unsplit', max(0, write - five - hour), price.input * kWrite5m),
      ('cache_read', read, price.cacheRead),
      ('output', output, price.output),
    ]) {
      tokens[name] = (tokens[name] ?? 0) + count;
      usd[name] = (usd[name] ?? 0) + usdOf(count, rate);
    }
    usd['spend'] = (usd['spend'] ?? 0) + (spent! as num);
  }
  return out;
}

double? _hits(Json of) {
  final read = of['cache_read']! as int;
  final sent = [
    for (final name in const ['cw_5m', 'cw_1h', 'unsplit', 'input'])
      of[name]! as int,
  ];
  return ratio(read, sent.fold(read, (sum, count) => sum + count));
}

Json _day(String day, _Day found, _Bucket? lost) => {
  'day': day,
  ...found.tokens,
  for (final name in _classes) '${name}_usd': found.usd[name],
  'usd': amountOf([
    for (final name in _classes) {'usd': found.usd[name]},
  ], 'usd'),
  'spend_usd': found.usd['spend'],
  'hit_ratio': _hits(found.tokens),
  'waste_usd': lost?.wastedUsd ?? 0.0,
  'cold_starts': lost?.coldStarts ?? 0,
};

/// The panel; [source] says where the prices in [book] are from.
Json tokenClasses(Database db, Filters filters, PriceBook book, String source) {
  final waste = _wasteOf(db, filters, book);
  final daily = [
    for (final one in byName(_days(db, filters, book)))
      _day(one.key, one.value, waste.days[one.key]),
  ];
  final compactions = _compactions(db, filters, book);
  final sums = {for (final name in _classes) name: countOf(daily, name)};
  return {
    'caption': kTokenClasses,
    'prices_source': source,
    'totals': {
      ...sums,
      'usd': amountOf(daily, 'usd'),
      'spend_usd': amountOf(daily, 'spend_usd'),
      'hit_ratio': _hits(sums),
      ...waste.totals,
      'compactions': countOf(compactions, 'count'),
      'compaction_usd': amountOf(compactions, 'est_usd'),
    },
    'daily': daily,
    'waste': waste.rows,
    'compactions': compactions,
  };
}
