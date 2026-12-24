import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/diff_log.dart';

void main() {
  final cases = jsonDecode(
    File('../contracts/relay-diffs.json').readAsStringSync(),
  );
  for (final Json c in (cases as List).cast<Json>()) {
    test('as on the PC: ${c['name']}', () {
      final before = jsonEncode(c['old']);
      final made = applyOp(c['op'] as Json, c['old']);
      // As text: the members' order and the numbers' form count too.
      expect(jsonEncode(made), jsonEncode(c['new']));
      expect(jsonEncode(c['old']), before);
    });
  }

  test('a packed value is read zipped or as text', () {
    const text = '{"a":null,"b":"ż"}';
    final zipped = base64Encode(gzip.encode(utf8.encode(text)));
    expect(jsonEncode(unpack({'z': zipped})), text);
    expect(jsonEncode(unpack({'j': text})), text);
  });
}
