import 'package:board/src/watch/cpus.dart';
import 'package:board/src/watch/crowd.dart';
import 'package:board/src/watch/heavy.dart';
import 'package:board/src/watch/meter.dart';
import 'package:board/src/watch/pc.dart';
import 'package:board/src/watch/waits.dart';
import 'package:python_compat/python_compat.dart';
import 'package:test/test.dart';

import 'fake_pc.dart';

const String _group = '/shared.slice/card.scope';

Waits _waits({
  String group = _group,
  double memory = 0,
  int hits = 0,
  double still = 0,
  double moved = 0,
  double disks = 0,
}) => Waits(
  group: group,
  memory: memory,
  hits: hits,
  still: still,
  moved: moved,
  disks: disks,
);

/// A build of 100 s with one thread that gets a tenth of a CPU. The share of
/// the time without memory or a disk, and the bytes and hits of each second.
Meter _run({
  double memory = 0,
  double disk = 0,
  double moved = 0,
  double others = 0,
  int hits = 0,
}) {
  final meter = Meter(0);
  for (var now = 2.0; now <= 100; now += 2) {
    final ready = now * (0.9 - (memory > disk ? memory : disk));
    meter.look(
      now,
      now * 0.1,
      {1: (now * 0.1, ready)},
      16,
      counters: _waits(
        memory: 500 + now * memory,
        hits: 3 + now.round() * hits,
        still: disk,
        moved: now * moved,
        disks: now * (others + moved),
      ),
    );
  }
  return meter;
}

void main() {
  test('the time a build would take alone', () {
    for (final (cpu, delay, alone) in <(double, double, double)>[
      (10, 0, 10), // One thread that always ran.
      (3, 7, 3), // One that got 3 of the 10 s.
      (0, 0, 10), // It waited for the network.
      (20, 60, 2.5), // Eight threads that got a quarter of their time.
      (160, 160, 10), // 32 threads on 16 CPUs: its own ones.
      (2, 2, 8), // 6 s asleep, then half speed.
    ]) {
      expect(aloneOf(10, cpu, delay, 16), closeTo(alone, 1e-9));
    }
  });

  test('a stretch with a gap or too few threads counts in full', () {
    final meter = Meter(0)..look(16, 1, {1: (1, 15)}, 16);
    expect(meter.alone, 16);
    meter.look(18, 9, {1: (1.1, 16.9)}, 16);
    expect([meter.alone, meter.unknown], [18, 18]);
  });

  test('a wait under the limit of its own scope is no other work', () {
    final own = Meter(0);
    final shared = Meter(0);
    for (var now = 2.0; now < 62; now += 2) {
      final threads = {1: (now / 2, now / 2)};
      own.look(now, now / 2, threads, 2.4, held: {'a.scope': now / 2});
      shared.look(now, now / 2, threads, 2.4);
    }
    // The first look only learns where the counter stands.
    expect(own.alone, closeTo(59, 0.01));
    expect(shared.alone, closeTo(30, 0.01));
    expect(own.waited, shared.waited);
  });

  test('its own threads that queue for a CPU are no full PC', () {
    for (final (others, isFull) in [(0.0, false), (2.8, false), (21.0, true)]) {
      final meter = Meter(0);
      for (var now = 0.0; now < 62; now += 2) {
        final each = now * (2.86 + others) / 24;
        meter.look(
          now == 0 ? 0.001 : now,
          2.86 * now,
          {1: (2.86 * now, 0.3 * now)},
          24,
          busy: {for (var cpu = 0; cpu < 24; cpu++) cpu: each},
        );
      }
      expect(meter.alone < kHeavy - 3, isFull);
    }
  });

  test('other work costs no more than the CPU time it took', () {
    final meter = Meter(0);
    for (var now = 0.0; now < 66; now += 2) {
      meter.look(
        now == 0 ? 0.001 : now,
        2.85 * now,
        {1: (2.85 * now, 2 * now)},
        24,
        busy: {0: now, 1: now, 2: now},
      );
    }
    expect(meter.alone, closeTo(64 * 0.95, 0.1));
  });

  test('a wait for a disk that other work kept busy goes', () {
    final meter = _run(disk: 0.8, moved: 2940000, others: 215000000);
    expect(meter.disk, closeTo(72.6, 0.1));
    expect(meter.alone, closeTo(17.4, 0.1));
    expect(meter.stalled, 0);
    expect(
      meter.text,
      contains('73 s waiting for a disk that other work kept busy'),
    );
    expect(isOwnFault(meter), isFalse);
  });

  test('a wait for a disk that the build itself uses stays', () {
    for (final (moved, others) in [(50e6, 215e6), (0.1e6, 20e6)]) {
      final meter = _run(disk: 0.9, moved: moved, others: others);
      expect(meter.alone, closeTo(100, 0.01));
      expect(meter.disk, 0);
    }
  });

  test('a page that was pushed out counts once, as memory', () {
    final meter = _run(
      memory: 0.8,
      disk: 0.8,
      moved: 5000000,
      others: 215000000,
    );
    expect(meter.stalled, closeTo(78.4, 0.1));
    expect(meter.alone, closeTo(11.6, 0.1));
    expect(meter.disk, 0);
    expect(meter.text, contains('78 s without memory, as other work had it'));
  });

  test('a build that fills its own memory limit is slow itself', () {
    final meter = _run(memory: 0.9, hits: 3);
    expect(meter.alone, closeTo(100, 0.01));
    expect(meter.stalled, 0);
  });

  test('in another group its counts start afresh', () {
    const own = '$_group/own';
    const busy = 300e6;
    final meter = Meter(0);
    void look(double now, Waits? waits) =>
        meter.look(now, 0, {1: (0, 0)}, 16, counters: waits);
    for (final (now, waits) in [
      (2.0, _waits(memory: 10, still: 1)),
      (4.0, _waits(group: own, memory: 90, still: 1, disks: busy)),
      (6.0, null),
      (8.0, _waits(group: own, memory: 99, still: 1, disks: 3 * busy)),
    ]) {
      look(now, waits);
      expect([meter.alone, meter.stalled, meter.disk], [now, 0, 0]);
    }
    look(10, _waits(group: own, memory: 100.5, disks: 4 * busy));
    expect([meter.alone, meter.stalled, meter.disk], [8.5, 1.5, 0]);
    // A process that ended took its bytes along: the wait is its own.
    look(
      12,
      _waits(group: own, memory: 100.5, still: 1, moved: -1, disks: 5 * busy),
    );
    expect([meter.alone, meter.disk], [10.5, 0]);
  });

  test('while its busiest thread ran it did not wait for a disk', () {
    final meter = Meter(0)
      ..look(0.001, 0, {1: (0, 0)}, 16, counters: _waits())
      ..look(
        2.001,
        1.5,
        {1: (1.4, 0), 2: (0.1, 0)},
        16,
        counters: _waits(still: 0.5, disks: 300000000),
      );
    expect(meter.alone, closeTo(1.4, 0.01));
    expect(meter.disk, closeTo(0.6, 0.01));
  });

  test('a CPU limit of another group starts its own count', () {
    final meter = Meter(0)..surroundings(45, (100, 80));
    expect(meter.throttled, isNull);
    meter.surroundings(35, (200, 105));
    expect([meter.throttled, meter.load], [0.25, 40]);
    meter.surroundings(null, (10, 1));
    expect(meter.throttled, 0.25);
    meter.surroundings(null, (20, 6));
    expect(meter.throttled, 0.5);
  });

  test('it reads what it wrote and goes on from there', () {
    void step(Meter meter, double now) => meter
      ..look(
        now,
        now,
        {7: (now, now / 2)},
        4,
        counters: _waits(memory: now / 4, disks: now),
        held: {'a.scope': now / 8},
        busy: {0: now, 1: now / 2},
      )
      ..surroundings(now, (now.round() * 10, now.round()));
    final one = Meter(0);
    step(one, 2);
    final text = pythonJsonEncode(one.toJson());
    final known = pythonJsonDecode(text)! as Map<String, Object?>;
    final two = Meter.fromJson(known);
    step(one, 4);
    step(two, 4);
    expect(two.toJson(), one.toJson());
    expect(two.alone, lessThan(4));
    expect(() => Meter.fromJson(const {}), throwsA(isA<TypeError>()));
  });

  test('only other work on the CPUs it may use counts', () {
    final (share, least) = crowd({0: 5, 1: 5}, {0: 7, 1: 5.5, 2: 9}, 2, 1);
    expect([share, least], [closeTo(0.5, 1e-9), closeTo(0.4, 1e-9)]);
    expect(crowd({}, {0: 7}, 2, 1), (1, 0)); // Nobody counted.
    final pc = FakePc.make()
      ..works(0)
      ..pinned[7] = Cpus.of([0, 9]);
    expect(coresOf(pc, [7, 8]), {0: 0.03});
  });

  group('the kernel says', () {
    late FakePc pc;
    const scope = 'card.scope';
    const call = '$scope/call';

    void state(int pid, List<String> threads) {
      for (final (at, letter) in threads.indexed) {
        final thread = pid + at;
        pc.write(
          '${pc.proc}/$pid/task/$thread/stat',
          '$thread (tokio (R) 1) $letter 1 1 0\n',
        );
      }
    }

    setUp(() => pc = FakePc.make());

    test('which limits hold a build', () {
      pc
        ..start(1, 0, 'sh', group: '$kSlice/$scope')
        ..tell('$kSlice/$scope', 'cpu.max', '240000 100000\n')
        ..tell(kSlice, 'cpu.max', 'max 100000\n')
        ..tell(
          '$kSlice/$scope',
          'cpu.stat',
          'nr_periods 9\nnr_throttled 3\nthrottled_usec 2500000\n',
        )
        ..tell(kSlice, 'cpu.stat', 'nr_periods 90\nthrottled_usec 9\n');
      expect(heldBack(pc, [1]), {'${pc.slice}/$scope': 2.5});
      expect(widthOf(pc, [1]), lessThanOrEqualTo(2.4));
      expect(periodsOf(pc, 1), (9, 3));
      expect(periodsOf(pc, 2), isNull);
    });

    test('how long each thread ran and stood ready', () {
      pc.write('${pc.proc}/7/task/8/schedstat', '1500000000 250000000 9\n');
      expect(threadsOf(pc, [7, 9]), {8: (1.5, 0.25)});
      pc.write('${pc.proc}/loadavg', '45.5 40 40 1/2 3\n');
      expect(loadOf(pc), 45.5);
    });

    test('what the group of most of the build waited for', () {
      for (final (pid, group) in [(1, scope), (2, call), (3, call)]) {
        pc.start(pid, 0, 'sh', group: group);
        state(pid, ['S']);
        pc.write(
          '${pc.proc}/$pid/io',
          'rchar: 999\nwchar: 999\nread_bytes: 4096\nwrite_bytes: 100\n',
        );
      }
      for (final disk in ['nvme0n1/device/x', 'sda/device/x', 'loop0/x']) {
        pc.write('${pc.system}/block/$disk', '');
      }
      for (final disk in ['nvme0n1', 'sda', 'loop0']) {
        pc.write('${pc.system}/block/$disk/stat', ' 9 0 1000 7 5 0 24 8 0\n');
      }
      pc.tell(
        call,
        'memory.pressure',
        'some avg10=0.00 total=9000000\nfull avg10=0.00 total=2500000\n',
      );
      expect(waitsOf(pc, [1, 2, 3]), isNull); // One counter is missing.
      pc.tell(call, 'memory.events.local', 'low 0\nmax 7\noom 0\n');
      expect(waitsOf(pc, [1, 2, 3])!.toJson(), {
        'group': '${pc.manager}/$call',
        'memory': 2.5,
        'hits': 7,
        'still': 0,
        'moved': 3 * 4196,
        'disks': 2 * 1024 * 512,
      });
      expect(waitsOf(pc, []), isNull);
    });

    test('that it stands still when none runs and one waits for a disk', () {
      final next = [
        ['S', 'D'],
        ['R', 'D'],
        ['S', 'S'],
      ].iterator;
      state(10, ['D', 'D']);
      state(20, ['S']);
      pc.whileResting = () {
        next.moveNext();
        state(10, next.current);
      };
      expect(stillOf(pc, [10, 20]), 0.5);
    });
  });
}
