import 'package:phone_relay/src/night.dart';
import 'package:phone_relay/src/pinger.dart';
import 'package:phone_relay/src/signals.dart';
import 'package:phone_relay/src/stop.dart';
import 'package:phone_relay/src/tree_diff.dart';
import 'package:phone_relay/src/wake.dart';
import 'package:rtdb_relay_dart/rtdb_relay_pc.dart';
import 'package:test/test.dart';

import 'world.dart';

Json _card(String id, String column, [String status = 'working']) => {
  'id': id,
  'column': column,
  'status': status,
};

Json _board(List<Json> cards) => {'tasks': cards};

final Json _rests = _board([_card('a', 'running')]);
final Json _asks = _board([_card('a', 'needs_you')]);

/// Keeps what it has to send.
class _Waker implements Waker {
  final List<({Map<String, String> data, bool quiet})> sent = [];
  RtdbError? error;

  @override
  Future<void> send(Map<String, String> data, {bool quiet = false}) async {
    if (error case final error?) throw error;
    sent.add((data: data, quiet: quiet));
  }

  List<(bool, String)> get asks => [
    for (final ping in sent) (ping.quiet, ping.data['needs_you']!),
  ];
}

/// A pinger with a clock of its own, and one phone.
class _Scene {
  new _(this.world, this.waker, String night) {
    pinger = Pinger(
      world.phone,
      waker,
      signals: Signals((banner, cause) => said.add(cause)),
      stop: stop,
      night: Night.of({'TODOIMPL_NIGHT': night}),
      log: (_, _) {},
      coalesce: const Duration(milliseconds: 5),
      clock: () => now,
    );
  }

  static Future<_Scene> make({String night = 'off', bool wants = true}) async {
    final world = await World.make();
    await world.unlock();
    await world.phone.put(world.path('presence/clients/$device'), {
      'notify': wants,
      'seen': kServerTime,
    });
    final scene = _Scene._(world, _Waker(), night);
    addTearDown(scene.stop.end);
    return scene;
  }

  final World world;
  final _Waker waker;
  final Stop stop = Stop();
  final List<String?> said = [];
  DateTime now = DateTime(2027, 1, 2, 12);
  late final Pinger pinger;

  /// The pinger looks several times while the clock stands still.
  Future<void> looks() =>
      Future<void>.delayed(const Duration(milliseconds: 60));

  void pass(int seconds) => now = now.add(Duration(seconds: seconds));
}

void main() {
  test('a card that still asks after the wait is one ping', () async {
    final scene = await _Scene.make();
    scene.pinger.onBoard(_rests, _asks);
    await scene.looks();
    scene.pass(19);
    await scene.looks();
    expect(scene.waker.asks, isEmpty);
    scene.pass(1);
    await scene.pinger.idle;
    expect(scene.waker.asks, [(false, '1')]);
    expect(scene.said, [null]);
  });

  test('a session that rests a moment is no news', () async {
    final scene = await _Scene.make();
    scene.pinger.onBoard(_rests, _asks);
    await scene.looks();
    scene.pass(15);
    scene.pinger.onBoard(_asks, _rests);
    await scene.pinger.idle;
    // The wait starts again.
    scene.pinger.onBoard(_rests, _asks);
    scene.pass(15);
    await scene.looks();
    expect(scene.waker.asks, isEmpty);
  });

  test('a card that stops waiting takes itself back quietly', () async {
    final scene = await _Scene.make();
    scene.pinger.onBoard(_rests, _asks);
    scene.pass(20);
    await scene.pinger.idle;
    scene.pinger.onBoard(_asks, _rests);
    await scene.pinger.idle;
    expect(scene.waker.asks, [(false, '1'), (true, '0')]);
  });

  test('the first board is no news', () async {
    final scene = await _Scene.make();
    scene.pinger.onBoard(null, _asks);
    scene.pass(60);
    await scene.pinger.idle;
    expect(scene.waker.asks, isEmpty);
  });

  test('without a phone that wants pings there is none', () async {
    final scene = await _Scene.make(wants: false);
    scene.pinger.onBoard(_rests, _asks);
    scene.pass(20);
    await scene.pinger.idle;
    expect(scene.waker.asks, isEmpty);
  });

  test('at night it waits', () async {
    final scene = await _Scene.make(night: '11:00-13:00');
    scene.pinger.onBoard(_rests, _asks);
    scene.pass(20);
    await scene.looks();
    expect(scene.waker.asks, isEmpty);
    scene.stop.end();
    await scene.pinger.idle;
    expect(scene.waker.asks, isEmpty);
  });

  test('a ping that fails is on the banner', () async {
    final scene = await _Scene.make();
    scene.waker.error = const RtdbError('no room');
    scene.pinger.onBoard(_rests, _asks);
    scene.pass(20);
    await scene.pinger.idle;
    expect(scene.said, [contains('no room')]);
  });
}
