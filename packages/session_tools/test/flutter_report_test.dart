import 'package:session_tools/src/flutter/report.dart';
import 'package:test/test.dart';

void main() {
  test('the last lines of the parts become one', () {
    final all = report(
      ['a\n00:03 +5 ~1: All tests passed!\n', 'b\n+2 -1: Some tests failed.\n'],
      [0, 1],
      2,
    );
    expect(
      all.text,
      'a\nb\n+7 ~1 -1: Some tests failed. (2 parts side by side)\n',
    );
    expect(all.code, 1);
  });

  test('a part with no test does not count', () {
    expect(report([], [kNoTests, 0], 2).code, 0);
    final none = report(['00:00 +0: No tests ran.'], [kNoTests], 1);
    expect(none.text, '+0: No tests ran. (1 parts side by side)\n');
    expect(none.code, kNoTests);
  });
}
