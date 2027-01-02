import 'dart:convert';
import 'dart:io';

import 'package:test/test.dart';
import 'package:token_store/src/streams.dart';

void main() {
  late Directory board;

  setUp(() => board = Directory.systemTemp.createTempSync('streams'));
  tearDown(() => board.deleteSync(recursive: true));

  File stream(String name) =>
      File('${board.path}/$name.stream.jsonl')
        ..parent.createSync(recursive: true);

  String result(String id) =>
      '${jsonEncode({'type': 'result', 'session_id': id, 'text': 'ż'})}\n';

  test('a session belongs to the first stream that names it', () {
    stream('b-0/worker-20').writeAsStringSync(result('one') + result('two'));
    stream('a-0/plan-check-10.5').writeAsStringSync(
      '{"type": "user", "text": "result", "session_id": "no"}\n'
      '{"type": "result", broken\n${result('one')}',
    );
    File('${board.path}/a-0/state.json').writeAsStringSync('{"repo": "todo"}');
    File('${board.path}/a-0/other.jsonl').writeAsStringSync(result('three'));
    expect(StreamIndex(board.path).sessionItems(), {
      'one': (item: 'a-0', repo: 'todo', stage: 'plan-check'),
      'two': (item: 'b-0', repo: '', stage: 'worker'),
    });
  });

  test('a grown stream is read on from its last whole line', () {
    final file = stream('a-0/worker-1');
    final half = result('two').substring(0, 20);
    file.writeAsStringSync(result('one') + half);
    final index = StreamIndex(board.path);
    expect(index.sessionItems().keys, ['one']);
    // What was read already is not read again.
    final old = utf8.encode(result('one'));
    file.writeAsStringSync('${'x' * (old.length - 1)}\n${result('two')}');
    expect(StreamIndex(board.path).sessionItems().keys, ['one', 'two']);
    // A shorter one is another stream.
    file.writeAsStringSync(result('six'));
    expect(StreamIndex(board.path).sessionItems().keys, ['six']);
  });

  test('without the folder there is nothing', () {
    expect(StreamIndex('${board.path}/none').sessionItems(), isEmpty);
  });
}
