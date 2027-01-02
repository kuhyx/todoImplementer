import 'dart:io';

import 'package:board/src/watch/cpus.dart';
import 'package:board/src/watch/disk.dart';
import 'package:board/src/watch/disk_share.dart';
import 'package:board/src/watch/halves.dart';
import 'package:board/src/watch/pc.dart';
import 'package:test/test.dart';

import 'fake_pc.dart';

const String _cap = '259:0 rbps=400000000 riops=10000\n';
const String _free = '259:0 rbps=max riops=max\n';
const String _cooling = '259:0 rbps=100000000 riops=2500\n';
const int _giga = 1 << 30;
const int _one = 11;
const int _two = 12;

Piece _piece(double size, [int? half]) =>
    Piece(const {}, 0, 0, use: size, half: half);

List<int?> _placed(List<Piece> pieces) {
  place(pieces, 2);
  return [for (final piece in pieces) piece.half];
}

Use _use(int pid, [double cpu = 0]) => (pids: {pid}, cpu: cpu);

void main() {
  group('CPUs', () {
    test('are read from a list of the kernel', () {
      expect(Cpus.parse('0-2,12,14-15\n').numbers, [0, 1, 2, 12, 14, 15]);
      expect(Cpus.parse('').isEmpty, isTrue);
      expect(Cpus.parse('3,5').first, 3);
    });

    test('of a real process change', () async {
      final process = await Process.start('sleep', ['20']);
      addTearDown(process.kill);
      final one = Cpus.of([affinityOf(process.pid)!.first]);
      setAffinityOf(process.pid, one);
      expect(affinityOf(process.pid), one);
      process.kill();
      await process.exitCode;
      expect(affinityOf(process.pid), isNull);
      setAffinityOf(process.pid, one); // Nothing happens.
    });
  });

  group('halves', () {
    final first = Cpus.parse('0-5,12-17');
    final last = Cpus.parse('6-11,18-23');
    final all = first | last;
    late FakePc pc;
    late Halves halves;

    /// Starts a process that runs behind everything.
    void startBehind(int pid) => pc
      ..tell('$kSlice/behind', 'cpu.idle', '1\n')
      ..start(pid, 1, 'dart2js', group: '$kSlice/behind')
      ..addThreads(pid, all);

    setUp(() {
      pc = FakePc.make()
        ..addCpus()
        ..addThreads(_one, all)
        ..addThreads(_two, all);
      halves = Halves(pc);
    });

    test('a half is the CPUs that share a cache', () {
      expect(cachesOf(pc), [first, last]);
      expect(halves.all, all);
    });

    test('two builds get a half each, a third joins the emptier one', () {
      expect(_placed([_piece(7, 1)]), [null]);
      expect(_placed([_piece(3), _piece(3)]), [0, 1]);
      expect(_placed([_piece(5, 0), _piece(3, 1), _piece(3)]), [0, 1, 1]);
      expect(_placed([_piece(10), _piece(3), _piece(3)]), [0, 1, 1]);
    });

    test('one moves only when that evens the halves out', () {
      expect(_placed([_piece(3, 0), _piece(3, 1), _piece(10, 1)]), [0, 0, 1]);
      final parted = _placed([_piece(3, 0), _piece(3, 0), _piece(0, 1)]);
      expect(parted.take(2).toSet(), {0, 1});
      expect(_placed([_piece(3, 0), _piece(2, 0), _piece(3, 1)]), [0, 0, 1]);
    });

    test('other work gets the half that the builds use least', () {
      final alone = _piece(3);
      place([alone], 2, company: true);
      expect(alone.half, 0);
      expect(aside([_piece(3, 0)], 2, null), 1);
      expect(aside([_piece(3, 1)], 2, 1), 0);
      expect(aside([_piece(5, 0), _piece(3, 1)], 2, 0), 0);
    });

    test('a build counts for three CPUs until it has shown its use', () {
      final piece = Piece(const {}, 0, 0, least: kNeed);
      expect(piece.size, kNeed);
      for (var second = 2.0; second < 42; second += 2) {
        piece.look((pids: const {}, cpu: 7 * second), second);
      }
      expect(piece.size, closeTo(7, 0.1));
    });

    test('each thread of two builds keeps to its half until one ends', () {
      halves.look({'one': _use(_one)}, at: 0);
      expect(pc.placeOf(_one), {all});
      halves.look({'one': _use(_one, 1), 'two': _use(_two)}, at: 2);
      expect(
        [pc.placeOf(_one), pc.placeOf(_two)],
        [
          {first},
          {last},
        ],
      );
      halves.look({'two': _use(_two, 1)}, at: 4);
      expect(
        [pc.placeOf(_one), pc.placeOf(_two)],
        [
          {all},
          {all},
        ],
      );
    });

    test('a build that chose its own CPUs keeps them', () {
      final own = Cpus.of([23]);
      pc.addThreads(_one, own);
      halves.look({'one': _use(_one), 'two': _use(_two)}, at: 0);
      expect(pc.placeOf(_one), {own});
      expect(pc.placeOf(_two), {last});
    });

    test('a build beside an emulator of the board gets the other half', () {
      pc
        ..start(20, 1, 'qemu-system-x86', group: '$kSlice/side.slice/e.service')
        ..start(21, 1, 'qemu-system-x86', group: '$kTerminals/studio.scope')
        ..addThreads(20, all)
        ..addThreads(21, all);
      halves.look({'build': _use(_one)}, at: 0);
      expect([_one, 20, 21].map(pc.placeOf), [
        {first},
        {last},
        {all},
      ]);
      halves.look({}, at: 2);
      expect(pc.placeOf(20), {all});
    });

    test('work behind everything leaves a half to the build', () {
      startBehind(30);
      halves.look({}, at: 0);
      expect(pc.placeOf(30), {all});
      halves.look({'build': _use(_one)}, at: 2);
      expect(
        [pc.placeOf(_one), pc.placeOf(30)],
        [
          {first},
          {last},
        ],
      );
      Halves(pc).look({}, at: 4); // A new server frees what the old one kept.
      expect(pc.placeOf(30), {all});
    });

    test('beside a game it keeps to the last cores', () {
      startBehind(30);
      pc.allow('6-11,18-23');
      halves.look({'build': _use(_one)}, at: 0);
      expect(pc.placeOf(_one), {all});
      expect(pc.placeOf(30), {Cpus.parse('10-11,22-23')});
      halves.look({}, at: 2);
      expect(pc.placeOf(30), {all});
      halves.look({'build': _use(_one)}, at: 4);
      pc.allow('0-23'); // The game ends before the build.
      halves.look({'build': _use(_one)}, at: 6);
      expect(
        [pc.placeOf(_one), pc.placeOf(30)],
        [
          {first},
          {last},
        ],
      );
      expect(lastCores(pc, Cpus.of([3])).numbers, [3]);
    });

    test('the nearest group says which CPUs a game leaves', () {
      expect(allowedOf(pc).isEmpty, isTrue);
      pc.write('${pc.groups}/user.slice/cpuset.cpus.effective', '6-7,18\n');
      expect(allowedOf(pc).numbers, [6, 7, 18]);
      pc.allow('8');
      expect(allowedOf(pc).numbers, [8]);
    });

    test('only slices of the idle class run behind the builds', () {
      pc
        ..tell('pygbuild.slice', 'cpu.idle', '1\n')
        ..tell('app.slice', 'cpu.idle', '0\n')
        ..start(41, 1, 'a', group: 'pygbuild.slice/run-1.scope')
        ..start(42, 1, 'b', group: 'app.slice/run-1.scope');
      expect(backgroundOf(pc), {41});
    });

    test('a PC with one cache is left alone', () {
      final small = FakePc.make()
        ..write('${pc.cpus}/cpu0/cache/index3/shared_cpu_list', '0-23\n')
        ..addThreads(_one, all)
        ..addThreads(_two, all);
      Halves(small).look({'one': _use(_one), 'two': _use(_two)}, at: 0);
      expect(small.placeOf(_one), {all});
    });
  });

  group('the disk', () {
    late FakePc pc;
    late DiskShare share;

    String file(String group, String name) =>
        pc.read('${pc.slice}/$group/$name');
    String limit(String group) => file(group, 'io.max');
    String dropped(String group) => file(group, 'memory.reclaim');
    void stat(String group, String text) =>
        pc.tell('$kSlice/$group', 'memory.stat', text);
    void fill(String group, int spare) =>
        stat(group, 'active_file 0\ninactive_file ${_giga + spare}\n');

    /// Fills the slice until its room is so many bytes too small.
    void lack(int missing) => pc
      ..tell(kSlice, 'memory.max', '${18 * _giga}\n')
      ..tell(kSlice, 'memory.current', '${14 * _giga + missing}\n');

    setUp(() {
      pc = FakePc.make()
        ..addDisk()
        ..start(7, 1, 'sh', group: '$kSlice/a.scope/deep')
        ..start(9, 1, 'sh', group: '$kSlice/b.scope')
        ..start(8, 1, 'sh', group: '$kTerminals/x')
        ..tell(kSlice, 'cgroup.subtree_control', 'cpu memory pids\n');
      share = DiskShare(pc, pc.root);
    });

    test('every card has a limit but the one that builds', () {
      share.look({7, 8, 99}); // 8 is of no card, 99 is gone.
      expect([limit('a.scope'), limit('b.scope')], [_free, _cap]);
      expect(pc.read('${pc.slice}/cgroup.subtree_control'), '+io');
      share.look({});
      expect([limit('a.scope'), limit('b.scope')], [_cap, _cap]);
    });

    test('the walks and the searches keep theirs whatever runs there', () {
      pc
        ..start(20, 1, 'sh', group: '$kSlice/$kWalks')
        ..start(21, 1, 'sh', group: '$kSlice/$kSearches');
      share.look({20, 21});
      expect(limit(kWalks), _cap);
      expect(limit(kSearches), '259:0 rbps=50000000 riops=2000\n');
      expect(file(kSearches, 'io.bfq.weight'), '1');
    });

    test('a limit is written once, and again without the controller', () {
      void control(String text) =>
          pc.tell(kSlice, 'cgroup.subtree_control', text);
      control('cpu io memory\n');
      share.look({});
      final file = File('${pc.slice}/a.scope/io.max')..deleteSync();
      share.look({});
      expect(file.existsSync(), isFalse);
      control('cpu memory\n');
      share.look({});
      expect(limit('a.scope'), _cap);
    });

    test('a new card gets a limit, one that ended is forgotten', () {
      share.look({});
      final folder = Directory('${pc.slice}/a.scope')
        ..deleteSync(recursive: true);
      pc.start(20, 1, 'sh', group: '$kSlice/c.scope');
      share.look({});
      expect(limit('c.scope'), _cap);
      folder.createSync();
      share.look({});
      expect(limit('a.scope'), _cap);
    });

    test('files stay in memory while the slice has room', () {
      fill('b.scope', 5 * _giga);
      lack(0);
      share.look({});
      pc
        ..tell(kSlice, 'memory.current', '${18 * _giga}\n')
        ..tell(kSlice, 'memory.max', 'max\n');
      share.look({});
      expect(dropped('b.scope'), '');
    });

    test('only what is missing goes, from the fullest group first', () {
      fill('a.scope', 1000);
      fill('b.scope', 3000);
      fill('c.scope', 2000);
      lack(4000);
      share.look({});
      expect(['a.scope', 'b.scope', 'c.scope'].map(dropped), [
        '',
        '3000 swappiness=0',
        '1000 swappiness=0',
      ]);
    });

    test('a search and a walk never fill the memory', () {
      fill(kSearches, 4096);
      fill(kWalks, 4096);
      share.look({});
      expect(dropped(kSearches), '4096 swappiness=0');
      expect(dropped(kWalks), '4096 swappiness=0');
    });

    test('a build, shared memory and a mapped file stay in memory', () {
      lack(_giga);
      fill('a.scope', 4096);
      const model = 3 * _giga;
      const mapped = 'file_mapped $model\nactive_file $model\n';
      stat('b.scope', '${mapped}file ${1 << 40}\ninactive_file $_giga\n');
      share.look({7});
      expect([dropped('a.scope'), dropped('b.scope')], ['', '']);
      stat('b.scope', '${mapped}inactive_file ${_giga + 4096}\n');
      share.look({7});
      expect(dropped('b.scope'), '4096 swappiness=0');
    });

    test('without the slice or a disk of its own nothing happens', () {
      File('${pc.proc}/self/mountinfo').deleteSync();
      DiskShare(pc, pc.root).look({7});
      expect(limit('a.scope'), '');
      DiskShare(FakePc.make()..addDisk(), pc.root).look({7});
    });

    test('its number is that of the whole disk', () {
      expect(share.disk, '259:0');
      final mounts = '${pc.proc}/self/mountinfo';
      pc.write(mounts, '1 1 259:0 / / rw\n2 1 0:31 / /tmp rw\n');
      expect(diskOf(pc, '/'), '259:0');
      expect(diskOf(pc, '/tmp'), isNull); // It is in the memory.
      expect(diskOf(pc, '/none/such'), isNull);
    });

    test('is hot until it has cooled down', () {
      expect(Heat(pc, '259:0').look(), isFalse); // It has no sensor.
      expect(Heat(pc, null).look(), isFalse);
      pc.warm(69.85);
      final heat = Heat(pc, '259:0');
      bool look(double degrees) {
        pc.warm(degrees);
        return heat.look();
      }

      expect(heat.look(), isFalse);
      expect([70.0, 69.0, 68.0, 69.0].map(look), [true, true, false, false]);
      expect(look(90), isTrue);
      File('${pc.system}/devices/nvme0/hwmon0/temp1_input').deleteSync();
      expect(heat.look(), isFalse);
    });

    test('while it is hot a card without a build reads less', () {
      pc.warm(72);
      final hot = DiskShare(pc, pc.root)..look({7});
      expect([limit('a.scope'), limit('b.scope')], [_free, _cooling]);
      pc.warm(60);
      hot.look({7});
      expect([limit('a.scope'), limit('b.scope')], [_free, _cap]);
    });

    test('systemd sets the same limit at its start', () {
      final lines = File('../../deploy/tmux-spawn-.scope.d/50-oom.conf')
          .readAsLinesSync();
      expect(lines, contains('IOReadBandwidthMax=/ 400M'));
      expect(lines, contains('IOReadIOPSMax=/ 10000'));
    });
  });
}
