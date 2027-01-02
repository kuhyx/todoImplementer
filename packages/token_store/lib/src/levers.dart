/// Every lever that was applied, proposed or passed over, and what it did.
///
/// A candidate is `applied` when a line of the ledger on the same metric is of
/// its day or later, `not applied` when a newer snapshot came without one,
/// else `proposed`. The titles never match the text of the ledger, so the
/// metric joins them. Snapshots from before 2026-10-18 have no `levers`: their
/// candidates are in the tables that the audit printed.
library;

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/history.dart';
import 'package:token_store/src/record.dart';

/// The metric that each candidate is to move.
const Map<String, String> kTitleMetric = {
  'Opus runs most subagent work': 'subagent_opus_usd_share',
  'Calls over the context budget': 'over_budget_usd_share',
  'Sessions started in ~': 'home_cwd_usd_share',
  'Independent tool calls not batched': 'batching_calls_per_msg',
  'Large Bash results': 'bash_big_result_share',
  'Always-loaded context grew': 'standing_tokens_est',
  'Images held in context': 'image_usd_share',
  'Unused MCP servers / skills': 'standing_tokens_est',
};

/// A row of the table `levers`.
typedef LeverRow = ({
  String source,
  String? date,
  String? lever,
  String metric,
  Object? baseline,
  double? predicted,
  double? actual,
  bool isLowerBetter,
  String status,
  String? outcome,
  String detail,
});

final RegExp _date = pythonRegExp(r'\d{4}-\d{2}-\d{2}');
final RegExp _bars = RegExp(r'^\|+|\|+$');
final RegExp _dashes = RegExp(r'^-*$');
final RegExp _number = RegExp(r'^(?=.*[0-9])[0-9]*\.?[0-9]*$');

/// The candidates in a table `| category | lever | evidence | est | action |`.
List<Json> parseCandidates(String markdown) {
  final rows = <Json>[];
  for (final line in pythonSplitLines(markdown)) {
    final cells = [
      for (final cell in pythonStrip(line).replaceAll(_bars, '').split('|'))
        pythonStrip(cell),
    ];
    if (cells.length != 5 || cells.first == 'category') continue;
    if (_dashes.hasMatch(cells.first)) continue;
    final est = cells[3].replaceFirst(RegExp(r'^\$+'), '').replaceAll(',', '');
    rows.add({
      'title': cells[1],
      'evidence': cells[2],
      'est_usd_per_day': _number.hasMatch(est) ? pythonFloatOf(est) : null,
      'action': cells[4],
      'metric': kTitleMetric[cells[1]] ?? '',
    });
  }
  return rows;
}

/// The day of a line of the ledger, else one that its text names.
String? ledgerDate(Json entry) => switch (entry['date']) {
  final String date => date,
  _ => _date.firstMatch(textOr(entry['lever']))?[0],
};

LeverRow _appliedRow(Json entry, Json metrics) {
  final verdict = scoreOf(entry, metrics);
  final undo = entry.containsKey('undo') ? pythonStrOf(entry['undo']) : '-';
  return (
    source: 'ledger',
    date: ledgerDate(entry),
    lever: verdict.lever,
    metric: verdict.metric,
    baseline: verdict.baseline,
    predicted: verdict.predicted,
    actual: verdict.actual,
    isLowerBetter: isLowerBetter(entry),
    status: 'applied',
    outcome: verdict.outcome,
    detail: '${verdict.note}; undo: $undo',
  );
}

LeverRow _candidateRow(Json lever, String day, Json metrics, String status) {
  final metric = textOr(lever['metric']);
  final est = textOr(lever['est_usd_per_day'], '-');
  final title = lever['title'];
  return (
    source: 'snapshot $day',
    date: day,
    lever: title == null ? null : pythonStrOf(title),
    metric: metric,
    baseline: switch (metrics[metric]) {
      final bool value => value ? 1 : 0,
      final value => value,
    },
    predicted: null,
    actual: null,
    isLowerBetter: true,
    status: status,
    outcome: null,
    detail:
        '${pythonStrOf(lever['evidence'])} -> ${pythonStrOf(lever['action'])}'
        ' (est \$$est/day)',
  );
}

Iterable<LeverRow> _candidates(
  List<Snapshot> snaps,
  Map<String, String> tables,
  List<LeverRow> applied,
) sync* {
  for (final (at, (:stem, :data)) in snaps.indexed) {
    final day = firstOf(stem, 10);
    final held = data['levers'];
    final levers = held is List<Object?>
        ? held.whereType<Json>()
        : parseCandidates(tables[day] ?? '');
    for (final lever in levers) {
      final metric = textOr(lever['metric']);
      final isApplied = applied.any(
        (row) =>
            row.metric == metric &&
            compareByCodePoint(row.date ?? '', day) >= 0,
      );
      final status = isApplied
          ? 'applied'
          : at + 1 < snaps.length
          ? 'not applied'
          : 'proposed';
      final metrics = objectOf(data['metrics']) ?? const {};
      yield _candidateRow(lever, day, metrics, status);
    }
  }
}

Iterable<LeverRow> _prunes(String report, List<LeverRow> applied) sync* {
  final days = [
    for (final day in namesIn('$report/prune'))
      if (pythonReadText('$report/prune/$day/PROPOSAL.md') case final text?)
        (day, text),
  ];
  for (final (at, (day, text)) in days.indexed) {
    final lines = [
      for (final line in pythonSplitLines(text))
        if (pythonStrip(line).isNotEmpty) line,
    ];
    final status = applied.any((row) => row.lever!.contains('prune $day'))
        ? 'applied'
        : at == days.length - 1
        ? 'proposed'
        : 'not applied';
    yield (
      source: 'prune $day',
      date: day,
      lever: lines.isEmpty
          ? 'prune $day'
          : lines.first.replaceFirst(RegExp('^[# ]+'), ''),
      metric: 'standing_tokens_est',
      baseline: null,
      predicted: null,
      actual: null,
      isLowerBetter: true,
      status: status,
      outcome: null,
      detail: lines.length > 1 ? lines[1] : '',
    );
  }
}

/// All levers below [report], the applied ones first; [tables] has the printed
/// candidates by the day of their snapshot.
List<LeverRow> leversOf(String report, Map<String, String> tables) {
  final snaps = snapshotsOf(report);
  final latest = snaps.isEmpty ? const <String, Object?>{} : snaps.last.data;
  final metrics = objectOf(latest['metrics']) ?? const {};
  final applied = [
    for (final entry in ledgerOf(report)) _appliedRow(entry, metrics),
  ];
  return [
    ...applied,
    ..._candidates(snaps, tables, applied),
    ..._prunes(report, applied),
  ];
}
