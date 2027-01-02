/// What the parts of a big `flutter test` say, as one run.
/// Python: `runner/flutter_report.py`.
library;

import 'dart:convert';

/// How `flutter test` ends when no test fits the filter.
const int kNoTests = 79;

// The reporter that only tells failures shows no time.
final RegExp _end = RegExp(
  r'^(?:\d+:\d\d )?(?:\+(\d+))?(?: ~(\d+))?(?: -(\d+))?: '
  r'(?:All (?:other )?tests passed!|Some tests failed\.|All tests skipped\.'
  r'|No tests ran\.)\s*$',
);

/// The text of all [parts] runs with one last line, and how it ended.
({String text, int code}) report(
  List<String> texts,
  List<int> codes,
  int parts,
) {
  final out = StringBuffer();
  final counts = [0, 0, 0];
  for (final line in texts.expand(const LineSplitter().convert)) {
    if (_end.firstMatch(line) case final end?) {
      for (var at = 0; at < 3; at++) {
        counts[at] += int.parse(end[at + 1] ?? '0');
      }
    } else {
      out.writeln(line);
    }
  }
  final ran = codes.where((code) => code != kNoTests);
  final code = ran.isEmpty
      ? kNoTests
      : ran.firstWhere((code) => code != 0, orElse: () => 0);
  final verdict = switch (code) {
    0 => 'All tests passed!',
    _ when ran.isEmpty => 'No tests ran.',
    _ => 'Some tests failed.',
  };
  final [passed, skipped, failed] = counts;
  out.writeln(
    '+$passed${skipped > 0 ? ' ~$skipped' : ''}'
    '${failed > 0 ? ' -$failed' : ''}: $verdict ($parts parts side by side)',
  );
  return (text: '$out', code: code);
}
