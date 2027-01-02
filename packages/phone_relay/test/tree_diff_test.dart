import 'dart:convert';
import 'dart:io';

import 'package:phone_relay/src/tree_diff.dart';
import 'package:test/test.dart';

void main() {
  final cases = jsonDecode(
    File('../../contracts/treediff-cases.json').readAsStringSync(),
  ) as List<Object?>;
  for (final each in cases.cast<Json>()) {
    test(each['name'], () {
      final made = diff(each['old'], each['new']);
      expect(jsonEncode(made), jsonEncode(each['patch']));
      final back = apply(each['old'], made);
      expect(jsonEncode(back), jsonEncode(each['new']));
    });
  }

  test('a whole number is not the same as one with a point', () {
    expect(diff(1, 1.0), [0, 1.0]);
    expect(diff([1], [1.0]), [
      2,
      [
        [1.0],
      ],
    ]);
  });

  test('a patch that reads past the old list does not fit', () {
    const patch = [
      2,
      [
        [0, 2],
      ],
    ];
    expect(() => apply(const [1], patch), throwsFormatException);
  });
}
