import 'dart:convert';
import 'dart:io';

import 'package:phone_relay/src/board_server.dart';
import 'package:phone_relay/src/done_log.dart';
import 'package:phone_relay/src/marks.dart';
import 'package:phone_relay/src/night.dart';
import 'package:phone_relay/src/signals.dart';
import 'package:phone_relay/src/sweep.dart';
import 'package:phone_relay/src/tree_diff.dart';
import 'package:rtdb_relay_dart/rtdb_relay_pc.dart';
import 'package:test/test.dart';

Answer _json(int status, Object? body) => (
  status: status,
  body: utf8.encode(jsonEncode(body)),
  type: 'application/json; charset=utf-8',
  tag: null,
);

Matcher _refuses(String code, String message, {bool retry = false}) => throwsA(
  isA<RequestError>()
      .having((error) => error.code, 'code', code)
      .having((error) => error.message, 'message', message)
      .having((error) => error.retry, 'retry', retry),
);

void main() {
  test('the night wraps midnight', () {
    final night = Night.of({});
    expect(night.has(DateTime(2027, 1, 2, 22, 54)), isFalse);
    expect(night.has(DateTime(2027, 1, 2, 22, 55)), isTrue);
    expect(night.has(DateTime(2027, 1, 3, 5, 54, 59)), isTrue);
    expect(night.has(DateTime(2027, 1, 3, 5, 55)), isFalse);
    expect(night.left(DateTime(2027, 1, 31, 23, 55)), const Duration(hours: 6));
    expect(night.left(DateTime(2027, 1, 3, 12)), Duration.zero);
    final off = Night.of({'TODOIMPL_NIGHT': 'off'});
    expect(off.has(DateTime(2027)), isFalse);
  });

  test('the done-log keeps writes over a restart, and old ones leave', () {
    final folder = Directory.systemTemp.createTempSync('done');
    addTearDown(() => folder.deleteSync(recursive: true));
    final path = '${folder.path}/done.jsonl';
    DoneLog(path)
      ..add('w', {'ok': true, 'text': 'a\u2028b ą 😀'}, durable: true)
      ..add('r', {'ok': true}, durable: false);
    final line = File(path).readAsStringSync();
    expect(line.codeUnits.every((unit) => unit < 128), isTrue);
    File(path).writeAsStringSync('no json\n', mode: FileMode.append);

    final said = <String>[];
    final again = DoneLog(path, log: (_, text) => said.add(text));
    expect(again['w'], {'ok': true, 'text': 'a\u2028b ą 😀'});
    expect(again['r'], isNull);
    expect(said, hasLength(1));
    expect(File(path).readAsStringSync(), line);

    final later = DateTime.now().add(const Duration(days: 31));
    expect(DoneLog(path, now: later)['w'], isNull);
    expect(File(path).readAsStringSync(), isEmpty);
  });

  test('a full disk does not make a click run twice', () {
    final said = <String>[];
    final log = DoneLog('/proc/no/done.jsonl', log: (_, text) => said.add(text))
      ..add('w', {'ok': true}, durable: true);
    expect(log['w'], {'ok': true});
    expect(said, hasLength(1));
  });

  test('a good answer is data without its ok, a bad one an error', () {
    expect(dataOf(_json(200, {'ok': true, 'a': 1})), {'a': 1});
    expect(dataOf(_json(200, {'ok': false, 'a': 1})), {'ok': false, 'a': 1});
    expect(dataOf(_json(200, [1])), {
      'data': [1],
    });
    final picture = (status: 200, body: [1, 2], type: 'image/png', tag: null);
    expect(dataOf(picture), {'png_b64': 'AQI='});
    final text = (status: 200, body: [0x61, 0xff], type: 'text/x', tag: null);
    expect(dataOf(text), {'text': 'a\ufffd'});
    expect(
      () => dataOf(_json(200, 'x' * 99), limit: 50),
      _refuses('too_large', 'the answer is over 0 MB'),
    );
    final named = {
      'error': {'code': 'conflict', 'message': 'no'},
    };
    expect(
      () => dataOf(_json(409, named)),
      _refuses('conflict', 'no', retry: true),
    );
    expect(() => dataOf(_json(409, {})), _refuses('disabled', 'HTTP 409'));
    expect(
      () => dataOf(_json(404, {'error': 'gone'})),
      _refuses('not_found', 'gone'),
    );
    expect(
      () => dataOf(_json(418, null)),
      _refuses('internal', 'HTTP 418', retry: true),
    );
  });

  test('a ping counts who waits, and not what runs by itself', () {
    Json card(String id, Json more) => {'id': id, ...more};
    final board = <String, Object?>{
      'tasks': [
        card('a', {'column': 'needs_you', 'status': 'x'}),
        card('b', {
          'column': 'needs_you',
          'needs': {'category': 'auto'},
        }),
        card('c', {
          'column': 'running',
          'needs': {'kind': 'run_failed'},
        }),
        'strange',
      ],
      'sessions': [
        card('a', {'column': 'needs_you', 'kind': 'finished'}),
      ],
    };
    final found = marked(board);
    expect(found, {
      'tasks/a': {'needs_you'},
      'tasks/c': {'failed'},
      'sessions/a': {'finished'},
    });
    final at = DateTime.fromMillisecondsSinceEpoch(5);
    expect(pingOf(found, at), {
      'v': '1',
      'needs_you': '1',
      'finished': '1',
      'failed': '1',
      'at': '0000000000005',
    });
    expect(
      adds(found, {
        'tasks/a': {'needs_you'},
      }),
      isFalse,
    );
    expect(adds(const {}, found), isTrue);
  });

  test('a banner says each change once', () {
    final said = <String?>[];
    Signals((_, cause) => said.add(cause))
      ..ok(.relay)
      ..ok(.relay)
      ..fail(.relay, 'x')
      ..fail(.relay, 'x')
      ..ok(.relay);
    expect(said, [null, 'x', null]);
  });

  test('the time of a ULID is in its name', () {
    expect(ulidTime('01ARZ3NDEKTSV4RRFFQ69G5FAV'), 1469922850259);
  });
}
