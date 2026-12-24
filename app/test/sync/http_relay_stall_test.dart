import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/sync/http_relay.dart';

String _board(String column) =>
    '{"build":"b","tasks":[{"id":"a1-0","title":"t","column":"$column",'
    '"status":"${column == 'done' ? 'done' : 'working'}"}],'
    '"columns":[{"id":"$column","label":"$column","count":1}]}';

/// The board's reads after [second] answered the second one its own way.
Future<List<String>> _columns(
  WidgetTester tester,
  Future<http.Response> Function() second,
) async {
  var reads = 0;
  final relay = HttpRelay(
    client: MockClient((_) async {
      reads++;
      if (reads == 2) return await second();
      return http.Response(_board(reads == 1 ? 'done' : 'running'), 200);
    }),
    base: Uri.parse('http://127.0.0.1:8786/'),
    csrf: 'x',
  );
  final seen = <String>[];
  final sub = relay.boards().listen(
    (Board b) => seen.add(b.tasks.first.column),
  );
  for (var i = 0; i < 60; i++) {
    await tester.pump(const Duration(seconds: 1));
  }
  unawaited(sub.cancel());
  await tester.pump(const Duration(minutes: 2));
  return seen;
}

void main() {
  testWidgets('a read that never answers does not stop the board', (t) async {
    final seen = await _columns(t, () => Completer<http.Response>().future);
    expect(seen, ['done', 'running']);
  });

  testWidgets('a read that fails its own way does not stop it', (t) async {
    final seen = await _columns(t, () async => throw StateError('fetch'));
    expect(seen, ['done', 'running']);
  });
}
