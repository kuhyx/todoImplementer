import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:python_compat/python_compat.dart';
import 'package:test/test.dart';
import 'package:token_store/src/api/tables.dart';
import 'package:token_store/src/record.dart';

/// The cases come from the Python twin: tool/write_table_cases.py.
void main() {
  final text = File('test/fixtures/table_cases.json').readAsStringSync();
  final all = pythonJsonDecode(text)! as Json;
  final payload = all['payload']! as Json;

  test('the whole first answer', () {
    expect(applyTables(payload, ''), all['first']);
  });

  for (final one in (all['cases']! as List<Object?>).cast<Json>()) {
    final defaults = one['defaults'] as Json?;
    final query = one['query']! as String;
    test('"$query"${defaults == null ? '' : ' over defaults'}', () {
      final found = applyTables(payload, query, {
        for (final MapEntry(:key, :value) in (defaults ?? const {}).entries)
          key: (value! as Json).cast<String, String>(),
      });
      final text = pythonJsonEncode(found);
      expect(
        '${sha256.convert(utf8.encode(text))}',
        one['sha256'],
        reason: text,
      );
    });
  }
}
