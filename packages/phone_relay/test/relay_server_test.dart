import 'dart:async';
import 'dart:io';

import 'package:phone_relay/src/board_server.dart';
import 'package:phone_relay/src/done_log.dart';
import 'package:phone_relay/src/guards.dart';
import 'package:phone_relay/src/handlers.dart';
import 'package:phone_relay/src/night.dart';
import 'package:phone_relay/src/pinger.dart';
import 'package:phone_relay/src/publisher.dart';
import 'package:phone_relay/src/relay_server.dart';
import 'package:phone_relay/src/signals.dart';
import 'package:phone_relay/src/stop.dart';
import 'package:phone_relay/src/wake.dart';
import 'package:rtdb_relay_dart/rtdb_relay_testing.dart';
import 'package:test/test.dart';

import 'world.dart';

void _quiet(String level, String text) {}

void main() {
  test('a result that the database refused is written again', () async {
    final world = await World.make();
    final db = await world.unlock();
    final canEnd = Completer<void>();
    var runs = 0;
    final server = RelayServer(
      db,
      'pc',
      {
        'task_start': (_) async {
          runs++;
          await canEnd.future;
          return {'data': <String, Object?>{}};
        },
      },
      Guards(DoneLog('${world.home.path}/done.jsonl'), log: _quiet),
      rescan: const Duration(milliseconds: 50),
      log: (level, text) => world.log.add(text),
    );
    unawaited(server.run());
    addTearDown(server.stop);
    final rid = await world.ask('task_start', {'card': 'abcd1234-0'});
    final put = 'PUT ${world.path('requests/$rid/result')}';
    world.db.failing[put] = 400;
    canEnd.complete();
    await eventually(
      () => world.log.any((text) => text.contains('$rid failed')),
    );
    expect(world.db.at(world.path('requests/$rid/result')), isNull);
    world.db.failing.remove(put);
    expect(await world.result(rid), containsPair('ok', true));
    expect(runs, 1);
  });

  test('a board that is away is an error only after a wait', () async {
    final world = await World.make();
    final db = await world.unlock();
    final closed = await ServerSocket.bind(InternetAddress.loopbackIPv4, 0);
    final port = closed.port;
    await closed.close();
    final signals = Signals((_, _) {});
    final night = Night.of(const {'TODOIMPL_NIGHT': 'off'});
    final table = handlersOf(
      BoardServer(port: port, token: 't'),
      Publisher(db, const {}, signals: signals, onBoard: (_, _) {}),
      Pinger(db, Waker(db), signals: signals, stop: Stop(), night: night),
      night: night,
      awayFor: const Duration(milliseconds: 200),
    );
    final watch = Stopwatch()..start();
    await expectLater(
      table['task_start']!({
        'body': {'card': 'abcd1234-0'},
      }),
      throwsA(isA<BoardAway>()),
    );
    expect(watch.elapsedMilliseconds, greaterThanOrEqualTo(200));
  });
}
