// The worker's patches, by the cases the PC side tests too.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/treediff.dart';

void main() {
  final cases = jsonDecode(
    File('../contracts/treediff-cases.json').readAsStringSync(),
  );
  for (final one in (cases as List).cast<Json>()) {
    test('${one['name']}', () {
      final now = applyDiff(one['old'], one['patch']);
      // As text: the order of the keys counts.
      expect(jsonEncode(now), jsonEncode(one['new']));
    });
  }

  test('what did not change is shared, not copied', () {
    final old = <String, dynamic>{
      'rows': [
        {'id': 'a', 'n': 1},
        {'id': 'b', 'n': 2},
      ],
    };
    final now = applyDiff(old, [
      1,
      {
        'rows': [
          2,
          [
            [0, 1],
            [
              1,
              [
                1,
                {
                  'n': [0, 3],
                },
                <String>[],
              ],
            ],
          ],
        ],
      },
      <String>[],
    ]);
    final rows = (now! as Json)['rows'] as List;
    expect(rows.first, same((old['rows'] as List).first));
    expect(rows.last, {'id': 'b', 'n': 3});
  });

  test('a patch that does not fit is refused', () {
    for (final (old, patch) in <(Object?, Object?)>[
      (1, setPatch),
      (
        <dynamic>[1],
        [
          2,
          <dynamic>[
            <dynamic>[0, 2],
          ],
        ],
      ),
      (
        <dynamic>[1],
        [
          2,
          <dynamic>[
            <dynamic>[
              5,
              <dynamic>[0, 1],
            ],
          ],
        ],
      ),
      (
        <dynamic>[1],
        [
          2,
          <dynamic>[1],
        ],
      ),
      (1, 'patch'),
    ]) {
      expect(() => applyDiff(old, patch), throwsFormatException);
    }
  });
}

const setPatch = [1, <String, dynamic>{}, <dynamic>[]];
