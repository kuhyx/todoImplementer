/// The dated snapshots of the token audit, and the ledger of what was applied.
///
/// `history/DAY[-TIME].json` is one snapshot for each run and never changes;
/// `ledger.jsonl` has one line for each applied lever: the number that it was
/// to move, its value before, and how to undo it.
library;

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// A move up to this part of the value before is noise.
const double kNoise = 0.03;

/// How far a prediction may miss, as a part of the move that it promised.
const double kPredictionTolerance = 0.2;

/// One snapshot with the name of its file, without `.json`.
typedef Snapshot = ({String stem, Json data});

/// The snapshots below [report] that can be read, oldest first.
///
/// The time inside decides: by name `2026-11-20.json` comes after
/// `2026-11-20-153247.json`.
List<Snapshot> snapshotsOf(String report) {
  final folder = '$report/history';
  final found = <Snapshot>[
    for (final name in namesIn(folder))
      if (name.endsWith('.json'))
        if (readObject('$folder/$name') case final data?)
          (stem: PythonPath(name).stem, data: data),
  ];
  String madeOf(Snapshot snap) => switch (snap.data['generated']) {
    // One without a time is older than all others.
    final String made => '1$made',
    _ => '0',
  };
  return sortedBy(found, (a, b) {
    final order = compareByCodePoint(madeOf(a), madeOf(b));
    return order != 0 ? order : compareByCodePoint(a.stem, b.stem);
  });
}

/// The lines of the ledger that name a metric and its value before.
List<Json> ledgerOf(String report) => [
  for (final line in readLines('$report/ledger.jsonl'))
    if (line.containsKey('metric') && line.containsKey('baseline')) line,
];

/// How one applied lever turned out.
typedef Verdict = ({
  String lever,
  String metric,
  double? baseline,
  double? predicted,
  double? actual,
  String outcome,
  String note,
});

String _outcome(double baseline, double actual, {required bool isLowerBetter}) {
  if (baseline == 0) return 'no baseline';
  final change = (actual - baseline) / baseline.abs();
  if (change.abs() <= kNoise) return 'no effect';
  return (isLowerBetter ? change < 0 : change > 0) ? 'helped' : 'regressed';
}

String _note(double baseline, double? predicted, double actual) {
  if (predicted == null || baseline == predicted) return '';
  final want = baseline - predicted;
  final drift = (baseline - actual - want).abs() / want.abs();
  return drift <= kPredictionTolerance
      ? 'prediction held'
      : 'prediction off by ${pythonFixed(drift * 100, 0)}%';
}

/// Compares the line [entry] of the ledger with the [metrics] of today.
Verdict scoreOf(Json entry, Json metrics) {
  final metric = pythonStrOf(entry['metric']);
  final lever = entry.containsKey('lever') ? pythonStrOf(entry['lever']) : '?';
  final baseline = pythonFloatOf(entry['baseline']);
  final predicted = pythonFloatOf(entry['predicted']);
  final actual = doubleOf(metrics[metric]);
  final String outcome;
  var note = '';
  if (actual == null) {
    outcome = 'unmeasured';
    note = 'metric absent from snapshot';
  } else {
    outcome = _outcome(
      baseline ?? 0,
      actual,
      isLowerBetter: isLowerBetter(entry),
    );
    note = _note(baseline ?? 0, predicted, actual);
  }
  return (
    lever: lever,
    metric: metric,
    baseline: baseline,
    predicted: predicted,
    actual: actual,
    outcome: outcome,
    note: note,
  );
}

/// Whether a smaller number is better for the lever in [entry].
bool isLowerBetter(Json entry) =>
    !entry.containsKey('lower_is_better') ||
    pythonTruthOf(entry['lower_is_better']);
