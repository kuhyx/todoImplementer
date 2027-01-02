/// What the models write: thoughts, text and calls of tools. Python:
/// `tokens_api/output.py`.
library;

import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/captions.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/api/rows.dart';
import 'package:token_store/src/prices.dart';
import 'package:token_store/src/record.dart';

/// The table of the longest answers has so many at most.
const int _most = 1000;

double _costs(PriceBook book, String model, int tokens) =>
    tokens * book.forModel(model).output / kPerMillion;

class _Day {
  int think = 0;
  int text = 0;
  int tool = 0;
  int output = 0;
  double outputUsd = 0;
  double spendUsd = 0;
}

List<Json> _daily(Database db, Filters filters, PriceBook book) {
  final days = <String, _Day>{};
  for (final row in db.select(
    'SELECT day, model, SUM(output) AS output, SUM(usd) AS usd FROM turns'
    ' WHERE$kTurnsClause GROUP BY day, model',
    filters.values,
  )) {
    final tokens = row['output'] as int;
    (days[row['day'] as String] ??= _Day())
      ..output += tokens
      ..outputUsd += _costs(book, row['model'] as String, tokens)
      ..spendUsd += row['usd'] as num;
  }
  for (final row in db.select(
    'SELECT day, SUM(out_think) AS think, SUM(out_text) AS text,'
    ' SUM(out_tool) AS tool FROM turn_detail WHERE$kTurnsClause GROUP BY day',
    filters.values,
  )) {
    (days[row['day'] as String] ??= _Day())
      ..think = (row['think'] as num).toInt()
      ..text = (row['text'] as num).toInt()
      ..tool = (row['tool'] as num).toInt();
  }
  return [
    for (final MapEntry(key: day, value: row) in byName<_Day>(days))
      {
        'day': day,
        'think': row.think,
        'text': row.text,
        'tool': row.tool,
        'output': row.output,
        'output_usd': row.outputUsd,
        'spend_usd': row.spendUsd,
        'output_share': ratio(row.outputUsd, row.spendUsd),
      },
  ];
}

List<Json> _longest(Database db, Filters filters, PriceBook book) {
  final parts = {
    for (final row in db.select(
      'SELECT key, ts, out_think, out_text, out_tool FROM turn_detail'
      ' WHERE$kTurnsClause'
      ' ORDER BY out_think + out_text + out_tool DESC LIMIT ?',
      [...filters.values, _most],
    ))
      (row['key'], row['ts']): row,
  };
  return [
    for (final row in db.select(
      'SELECT ts, key, model, output, usd FROM turns WHERE$kTurnsClause'
      ' ORDER BY output DESC LIMIT ?',
      [...filters.values, _most],
    ))
      {
        for (final name in const ['ts', 'key', 'model', 'output'])
          name: row[name],
        'output_usd': _costs(
          book,
          row['model'] as String,
          row['output'] as int,
        ),
        'usd': row['usd'],
        'think': parts[(row['key'], row['ts'])]?['out_think'],
        'text': parts[(row['key'], row['ts'])]?['out_text'],
        'tool': parts[(row['key'], row['ts'])]?['out_tool'],
      },
  ];
}

/// The panel.
Json output(Database db, Filters filters, PriceBook book) {
  final daily = _daily(db, filters, book);
  final made = amountOf(daily, 'output_usd');
  final spent = amountOf(daily, 'spend_usd');
  return {
    'caption': kOutput,
    'totals': {
      for (final name in const ['think', 'text', 'tool', 'output'])
        name: countOf(daily, name),
      'output_usd': made,
      'spend_usd': spent,
      'output_share': ratio(made, spent),
    },
    'daily': daily,
    'longest': _longest(db, filters, book),
  };
}
