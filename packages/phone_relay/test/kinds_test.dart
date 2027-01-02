import 'dart:convert';
import 'dart:io';

import 'package:phone_relay/src/kinds.dart';
import 'package:phone_relay/src/tree_diff.dart';
import 'package:test/test.dart';

/// `contracts/relay-calls.json` is made by the Python twin.
void main() {
  final rows = (jsonDecode(
    File('../../contracts/relay-calls.json').readAsStringSync(),
  ) as List<Object?>).cast<Json>();

  test('each kind calls the route of its twin', () {
    for (final row in rows) {
      final kind = row['kind']! as String;
      final call = routedKinds[kind]!(row['body']! as Json);
      expect(call.target, row['target'], reason: kind);
      expect(call.lane == .act ? 'POST' : 'GET', row['method'], reason: kind);
      expect(call.lane, laneOf(kind), reason: kind);
      if (call.lane == .act) expect(call.body, row['sent'], reason: kind);
    }
  });

  test('the twin has the same kinds', () {
    expect({for (final row in rows) row['kind']}, routedKinds.keys.toSet());
  });
}
