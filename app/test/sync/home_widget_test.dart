// 7fedabfb-3 (kuhy accepted it, 2026-12-29): the counts and the running tasks
// on his home screen, so a short check on progress needs no start of the app.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/shell/night_lock.dart';
import 'package:todo_implementer/sync/home_widget.dart';

import '../support/fakes.dart';
import '../support/relay_db.dart';

const _channel = MethodChannel('todoimpl/widget');

final _noon = DateTime(2026, 12, 29, 9, 5);

Board _board(List<Json> cards, {List<Json> sessions = const []}) =>
    Board.fromJson(boardJson(cards, extra: {'sessions': sessions}));

Json _session(String id, String column) => {
  'id': id,
  'column': column,
  'kind': 'working',
  'title': 'Session $id',
  'current': 'says $id',
};

void main() {
  final messenger =
      TestWidgetsFlutterBinding.ensureInitialized().defaultBinaryMessenger;

  /// What `Widget.kt` was told to show.
  final shown = <Json>[];
  var broken = false;
  setUp(() {
    shown.clear();
    broken = false;
    messenger.setMockMethodCallHandler(_channel, (call) async {
      if (broken) throw PlatformException(code: 'gone');
      if (call.method == 'show') {
        shown.add(jsonDecode(call.arguments as String) as Json);
      }
      return null;
    });
  });
  tearDown(() => messenger.setMockMethodCallHandler(_channel, null));

  /// `Widget.kt` calls [method]; the answer, or the error it got.
  Future<Object?> ask(String method) async {
    final answer = Completer<ByteData?>();
    await messenger.handlePlatformMessage(
      _channel.name,
      _channel.codec.encodeMethodCall(MethodCall(method)),
      answer.complete,
    );
    return _channel.codec.decodeEnvelope((await answer.future)!);
  }

  test('it has the counts of the board, and what runs with its step', () {
    final board = _board(
      [
        card('a', column: 'running'),
        {
          ...card('b', column: 'running', title: 'demo'),
          'parts': [
            {'id': 'b-0', 'title': 'Build it', 'state': 'done'},
            {'id': 'b-1', 'title': 'Test it', 'state': 'working'},
            {'id': 'b-2', 'title': 'Ship it', 'state': 'todo'},
          ],
        },
        card('c', column: 'running', repo: null),
        card('d', column: 'needs_you'),
        card('e', column: 'done'),
        card('f', column: 'done'),
        card('g'),
      ],
      sessions: [_session('s', 'running'), _session('t', 'needs_you')],
    );
    final json = widgetBoard(board, _noon);
    expect(
      [json['running'], json['needs_you'], json['done'], json['at']],
      [4, 2, 2, '09:05'],
    );
    final rows = {
      for (final r in objs(json, 'rows')) '${r['what']} ${r['id']}': r['step'],
    };
    expect(rows, {
      // the repo's name says no step: its last words do
      'card a': 'doing a',
      'card b': '2 tasks: Test it',
      'card c': 'doing c',
      'session s': 'says s',
    });
  });

  test('at night it has nothing of the board, and reads nothing', () async {
    final day = nightClock;
    nightClock = () => DateTime(2026, 12, 29, 23);
    addTearDown(() => nightClock = day);
    var reads = 0;
    final widget = HomeWidget(
      read: () async {
        reads++;
        return null;
      },
    )..listen();
    await ask('refresh');
    await widget.from(_board([card('a', column: 'running')]));
    expect(shown, [
      {'closed': true},
    ]);
    expect(reads, 0);
  });

  test('a board is shown once, and again after a failure', () async {
    final widget = HomeWidget(read: () async => null);
    final board = _board([card('a', column: 'running')]);
    await widget.from(board);
    await widget.from(board);
    expect(shown, hasLength(1));
    broken = true;
    await widget.from(_board([]));
    broken = false;
    await widget.from(_board([]));
    expect(shown, hasLength(2));
    expect(shown.last['running'], 0);
  });

  test('asks at the same time share one read; offline shows nothing', () async {
    var reads = 0;
    var held = Completer<Board?>();
    HomeWidget(
      read: () {
        reads++;
        return held.future;
      },
    ).listen();
    final both = [ask('refresh'), ask('refresh')].wait;
    await pumpEventQueue();
    held.complete(_board([card('a', column: 'running')]));
    await both;
    expect(reads, 1);
    expect(shown.single['running'], 1);

    held = Completer()..complete(null);
    await ask('refresh');
    expect(reads, 2);
    expect(shown, hasLength(1), reason: 'the old numbers keep their time');

    held = Completer()..completeError(StateError('signed out'));
    await expectLater(ask('refresh'), throwsA(isA<PlatformException>()));
    held = Completer()..complete(_board([]));
    await ask('refresh');
    expect(shown, hasLength(2), reason: 'the next read comes');
  });

  test('without the app it reads the board once the key is open', () async {
    final db = RelayDb()
      ..pack('board', boardJson([card('a', column: 'running')]));
    var open = false;
    final read = widgetReader(db.client, () async => open);
    expect(await read(), isNull);
    expect(db.asked, isEmpty);
    open = true;
    expect((await read())!.tasks.single.id, 'a');
    expect(await widgetReader(RelayDb().client, () async => true)(), isNull);
  });
}
