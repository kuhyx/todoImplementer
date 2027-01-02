import 'dart:convert';
import 'dart:io';

import 'package:phone_relay/src/envelope.dart';
import 'package:phone_relay/src/handlers.dart';
import 'package:phone_relay/src/tree_diff.dart';
import 'package:test/test.dart';

const _python = '../../.venv/bin/python';
const _twin = '''
import json, sys
from todoimpl.relay import envelope
rows = json.load(sys.stdin)
done = [envelope.normalized(r) for r in rows]
print(json.dumps([[d, envelope.problem(d)] for d in done]))
''';

const _values = <Object?>[
  null, true, false, 0, -1, 1.5, '', 'x', '../..', 'a/b', 'ą', '😀', //
  'x.png', 'a.JPG', 'abcd1234-0', 'abcd1234-0\n', '0123456789ab',
  '/panel/x?y', '/plan-weeks', '', <Object?>[], <String, Object?>{},
  <String, Object?>{'a': 1},
];

Json _without(Json map, String key) => {...map}..remove(key);

/// Each good request, and it with one member gone, strange or too much.
Iterable<Json> _requests() sync* {
  final calls = jsonDecode(
    File('../../contracts/relay-calls.json').readAsStringSync(),
  ) as List<Object?>;
  final bodies = [
    for (final row in calls.cast<Json>())
      (row['kind']! as String, row['body']! as Json),
    ('snapshot_refresh', <String, Object?>{}),
    ('notify_test', <String, Object?>{}),
    ('image_upload', {'data_b64': 'QQ=='}),
    ('image_upload', {'data_b64': 'QQ==', 'name': 'x' * 201}),
    ('image_upload', {'data_b64': 'QQ==', 'name': '😀' * 200}),
    ('task_detail', {'card': 'abcd1234-0', 'diff': false}),
    (
      'session_mark',
      {
        'args': {'id': 'x'},
      },
    ),
  ];
  for (final (kind, body) in bodies) {
    final good = <String, Object?>{
      'kind': kind,
      'dev': '2e7ce595-0a13-48e0-9bf2-cf7282a66964',
      'sent_at': 5,
      'created': 6,
      'body': body,
    };
    yield good;
    yield {...good, 'z': 1};
    yield {...good, 'more': 1};
    for (final key in good.keys.skip(1)) {
      yield _without(good, key);
      for (final value in _values) {
        yield {...good, key: value};
      }
    }
    for (final key in [...body.keys, 'before', 'after', 'name', 'diff']) {
      yield {...good, 'body': _without(body, key)};
      for (final value in _values) {
        yield {
          ...good,
          'body': {...body, key: value},
        };
      }
    }
  }
}

void main() {
  test('the twin refuses the same requests for the same reason', () async {
    final rows = _requests().toList();
    final process = await Process.start(
      _python,
      ['-c', _twin],
      environment: {'PYTHONPATH': '../../server'},
    );
    process.stdin.write(jsonEncode(rows));
    await process.stdin.close();
    final said = await utf8.decodeStream(process.stdout);
    expect(await process.exitCode, 0);
    final twins = jsonDecode(said) as List<Object?>;
    expect(twins, hasLength(rows.length));
    for (final (index, twin) in twins.indexed) {
      final request = normalized(rows[index]);
      final mine = [request, problemOf(request)];
      expect(mine, twin, reason: jsonEncode(rows[index]));
    }
  }, skip: File(_python).existsSync() ? false : 'no Python here');

  test('the first bytes prove a picture', () {
    String? kind(String text) => pictureKind(latin1.encode(text));
    expect(kind('\x89PNG\r\n\x1a\nmore'), 'png');
    expect(kind('\xff\xd8\xffmore'), 'jpg');
    expect(kind('GIF89a'), 'gif');
    expect(kind('RIFF1234WEBP'), 'webp');
    expect(kind('RIFF1234WAVE'), isNull);
    expect(kind(''), isNull);
  });
}
