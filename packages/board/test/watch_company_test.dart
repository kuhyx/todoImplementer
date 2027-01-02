import 'dart:io';

import 'package:board/src/files.dart';
import 'package:board/src/queue/ticket.dart';
import 'package:board/src/watch/company.dart';
import 'package:board/src/watch/meter.dart';
import 'package:board/src/watch/use.dart';
import 'package:test/test.dart';

import 'fake_pc.dart';

const String _apk = 'flutter build apk --release';
const int _pid = 4000001; // No such process.
const String _disk = '259:0';

Ticket _held([int number = 1, String command = _apk]) =>
    Ticket(number, pid: _pid, state: 'held', card: 'c1-0', command: command);

Meter _ran(
  double alone, {
  double wall = 70,
  double unknown = 0,
  double cpus = 3,
}) => Meter(100)
  ..last = 100 + wall
  ..alone = alone
  ..unknown = unknown
  ..cpu = cpus * alone;

void main() {
  late FakePc pc;
  setUp(
    () => pc = FakePc.make()
      ..addCpus()
      ..addDisk()
      ..asks(0, 0, 0)
      ..works(0),
  );

  group('the PC holds', () {
    /// Looks at 100 and at 110 s, with [change] in between.
    int most(void Function() change) {
      final use = PcUse(pc, _disk, most: kMany)..look(100, {});
      change();
      return use.look(110, {});
    }

    test('fewer builds the more other work there is', () {
      for (final (others, most) in [
        ...[(0, 3), (4, 3), (5, 2), (7, 2), (9, 1), (24, 1)],
      ]) {
        pc.works(0);
        final use = PcUse(pc, _disk, most: kMany)..look(100, {'a': 50});
        pc.works(10 * (others + 6));
        expect(use.look(110, {'a': 110}), most, reason: '$others CPUs');
      }
    });

    test('fewer beside a game that takes half of the cores', () {
      expect(
        most(
          () => pc
            ..allow('6-11,18-23')
            ..works(20),
        ),
        1,
      );
      expect(coresFor(pc), 6);
      expect(coresFor(FakePc.make()), Platform.numberOfProcessors);
    });

    test('as many as before after a short look; old ones are forgotten', () {
      final use = PcUse(pc, null, most: kMany)..look(100, {});
      pc.works(24 * 5);
      expect(use.look(105, {}), 3);
      expect(use.look(110, {}), 1);
      expect(use.look(130, {}), 1);
      expect(use.look(140, {}), 3);
    });

    test('one build while the disk is full', () {
      expect(most(() => pc.asks(1000, 5000, 9500)), 1);
      pc.asks(0, 0, 0);
      expect(most(() => pc.asks(100000, 20000, 9500)), 3); // Busy and quick.
      pc.asks(0, 0, 0);
      expect(most(() => pc.asks(1000, 5000, 4000)), 3); // Mostly idle.
    });

    test('one build while a hot disk is busy', () {
      for (final (degrees, busy, count) in [
        ...[(71.0, 6000, 1), (71.0, 4000, 3), (68.0, 6000, 3)],
      ]) {
        pc
          ..warm(degrees)
          ..asks(0, 0, 0);
        expect(most(() => pc.asks(100000, 20000, busy)), count);
      }
    });
  });

  test('a build has one name in all its runs', () {
    for (final (command, kind) in [
      (
        '/x/bin/flutter build apk --release --build-number=7',
        'flutter build apk --release --build-number',
      ),
      (
        'flutter test -j 22 test/a_test.dart lib.dart test/ui',
        'flutter test -j',
      ),
      (
        'flutter build apk ${'--release ' * 10}--target-pl',
        'flutter build apk${' --release' * 10}',
      ),
      ('', ''),
    ]) {
      expect(kindOf(command), kind);
    }
  });

  group('a build', () {
    late FakeHeavy heavy;
    late Company company;
    Company restart() => Company(pc, pc.root, heavy, disk: _disk);
    List<String> said() =>
        File('${pc.root}/build.most').readAsStringSync().trim().split(' ');
    List<String> last() => [
      for (final word in said().skip(2)) word.split('=').last,
    ];
    Future<String> most(Ticket build, [Meter? ran]) async {
      if (ran != null) company.ended(build, ran);
      await company.look([build], {}, {});
      return last().single;
    }

    setUp(() {
      heavy = FakeHeavy(pc.env, 'kuhyx/x');
      company = restart();
    });

    test('near the limit gets no company', () async {
      expect(await most(_held()), '2'); // Nobody has timed it.
      expect(said(), ['160', '3', '000000000001:$_pid=2']);
      expect(await most(_held(), _ran(40)), '3');
      expect(await most(_held(), _ran(50)), '2');
      expect(await most(_held(), _ran(58)), '1');
      expect(await most(_held(), _ran(20, wall: 9)), '1'); // It failed.
      expect(await most(_held(), _ran(20, unknown: 6)), '1');
      expect(await most(_held(), _ran(20)), '1'); // Most work was done.
      company = restart();
      await company.look(
        [_held(), _held(2, 'ninja'), _held(3, 'cargo build')],
        {},
        {},
      );
      expect(last(), ['1', '1', '2']);
      for (var run = 0; run < 5; run++) {
        company.ended(_held(), _ran(30));
      }
      expect(await most(_held()), '3');
    });

    test('beside a game has company only when it is known as short', () async {
      pc.allow('6-11,18-23');
      expect(await most(_held()), '1');
      expect(await most(_held(), _ran(40)), '2');
      expect(await most(_held(), _ran(50)), '1');
      pc.allow('0-23'); // The game has ended.
      expect(await most(_held()), '2');
    });

    test('that turns out long gets no new company', () async {
      final one = _held();
      final next = _held(2, 'flutter test --coverage');
      const key = (1, _pid);
      Future<List<String>> look(double? past, Meter ran) async {
        if (past != null) company.ended(one, _ran(past));
        await company.look([one, next], {key: 1}, {key: ran});
        return last();
      }

      for (final (past, ran, most) in <(double?, double, int)>[
        ...[(null, 20, 2), (null, 50, 2), (null, 54, 1), (null, 150, 1)],
        ...[(28, 20, 3), (28, 46, 2), (28, 54, 1)],
      ]) {
        expect(await look(past, _ran(ran)), ['$most', '2']);
      }
      // One that only waits slows nobody down.
      for (final (past, cpus, most) in <(double, double, String)>[
        ...[(28, 0.3, '2'), (351, 0.3, '2'), (351, 1, '1')],
      ]) {
        expect((await look(past, _ran(351, cpus: cpus))).first, most);
      }
    });

    test('outside a repo is known by its folder', () async {
      heavy.repo = null;
      company = restart();
      final times = File('${pc.root}/build-times.json');
      await most(_held());
      company.ended(_held(), _ran(58));
      expect(times.existsSync(), isFalse); // It was gone before.
      Directory('${pc.proc}/$_pid').createSync();
      Link('${pc.proc}/$_pid/cwd').createSync('/apps/diet');
      company = restart();
      await most(_held());
      company.ended(_held(), _ran(58));
      expect(readJson(times.path), {
        '/apps/diet $_apk': [58.0],
      });
    });

    test('starts after a restart with what the old board said', () async {
      for (final (text, most) in [
        ...[('1798882350 1 1:2=1\n', '1'), ('1798882350 9\n', '3'), ('', '3')],
      ]) {
        File('${pc.root}/build.most').writeAsStringSync(text);
        await restart().look([], {}, {});
        expect(said(), ['160', most]);
      }
    });

    test('is forgotten once 500 others are newer', () async {
      for (final n in [for (var n = 0; n < 500; n++) n, 0, 500]) {
        await company.look([_held(1, 'make b$n')], {}, {});
        company.ended(_held(1, 'make b$n'), _ran(30));
        await company.look([], {}, {});
      }
      final known =
          readJson('${pc.root}/build-times.json')! as Map<String, Object?>;
      expect(known, hasLength(500));
      expect(known['kuhyx/x/ make b0'], [30.0, 30.0]);
      expect(known.keys.first, 'kuhyx/x/ make b2');
      expect(known.keys.last, 'kuhyx/x/ make b500');
    });
  });
}
