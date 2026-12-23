import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:todo_implementer/sync/early_client.dart';
import 'package:todo_implementer/sync/page_env.dart';

void main() {
  final base = Uri.parse('http://127.0.0.1:8786/');

  test(
    'a read sent ahead answers its GET once, every other goes out',
    () async {
      final sent = <String>[];
      final early = {'/api/board': '{"é":1}', '/api/merges?x=1': '{}'};
      final client = EarlyClient(
        MockClient((r) async {
          sent.add('${r.method} ${r.url.path}');
          return http.Response('net', 200);
        }),
        (target) => early.containsKey(target)
            ? Future.value(early.remove(target))
            : null,
      );
      addTearDown(client.close);
      await client.post(base.resolve('/api/board'));
      expect((await client.get(base.resolve('/api/board'))).body, '{"é":1}');
      expect((await client.get(base.resolve('/api/merges?x=1'))).body, '{}');
      expect((await client.get(base.resolve('/api/board'))).body, 'net');
      expect(sent, ['POST /api/board', 'GET /api/board']);
    },
  );

  test('a read ahead that failed is sent again', () async {
    final client = EarlyClient(
      MockClient((_) async => http.Response('net', 200)),
      (_) => Future.value(),
    );
    expect((await client.get(base.resolve('/api/board'))).body, 'net');
    expect(takeEarly('/api/board'), isNull); // the phone reads nothing ahead
  });
}
