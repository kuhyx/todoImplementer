import 'dart:io';

import 'package:board/src/watch/cpus.dart';
import 'package:board/src/watch/heavy.dart';
import 'package:board/src/watch/pc.dart';
import 'package:test/test.dart';

/// A computer of files in a temp folder. It moves and stops no real process.
class FakePc extends Pc {
  new _(this.top) : super(proc: '$top/proc', system: '$top/sys');

  /// An empty one that goes away after the test.
  factory make() {
    final top = Directory.systemTemp.createTempSync('pc').path;
    addTearDown(() => Directory(top).deleteSync(recursive: true));
    for (final folder in ['proc', 'sys/devices/system/cpu', 'run']) {
      Directory('$top/$folder').createSync(recursive: true);
    }
    final pc = FakePc._(top);
    Directory(pc.slice).createSync(recursive: true);
    return pc;
  }

  final String top;

  /// The folder of the runs and of the queue.
  String get root => '$top/run';

  late final Map<String, String> env = {
    'HOME': top,
    'TODOIMPL_HOME': root,
    'TODOIMPL_ERROR_STATE_ROOT': '$top/state',
  };

  /// The processes that were put into a group, by its path below [manager].
  final Map<String, List<int>> moved = {};
  final List<(int, ProcessSignal)> signals = [];
  final Map<int, Cpus> pinned = {};
  void Function() whileResting = () {};
  double time = 100;

  @override
  double get clock => time;

  @override
  double get now => time;

  @override
  void rest(Duration time) => whileResting();

  @override
  bool signal(int pid, ProcessSignal signal) {
    signals.add((pid, signal));
    return true;
  }

  @override
  Cpus? affinity(int thread) => pinned[thread];

  @override
  void setAffinity(int thread, Cpus cpus) => pinned[thread] = cpus;

  @override
  void move(int pid, String folder) {
    if (!Directory(folder).existsSync()) throw FileSystemException('', folder);
    (moved[folder.replaceFirst('$manager/', '')] ??= []).add(pid);
  }

  void write(String path, String text) => File(path)
    ..parent.createSync(recursive: true)
    ..writeAsStringSync(text);

  /// Writes [text] to the file [name] of the [group] below [manager].
  void tell(String group, String name, String text) =>
      write('$manager/$group/$name', text);

  /// Starts a process; the words of [command] are apart by a space.
  void start(int pid, int parent, String command, {required String group}) {
    uses(pid, 0, parent);
    final name = command.split(' ').first.split('/').last;
    write('$proc/$pid/comm', '$name\n');
    write('$proc/$pid/cmdline', '${command.replaceAll(' ', '\x00')}\x00');
    write('$proc/$pid/environ', 'HOME=/h\x00');
    final below = '$manager/$group'.replaceFirst(groups, '');
    write('$proc/$pid/cgroup', '0::$below\n');
    final file = File('$manager/$group/cgroup.procs');
    file.parent.createSync(recursive: true);
    file.writeAsStringSync('$pid\n', mode: FileMode.append);
  }

  /// Says that [pid] used so many clock ticks.
  void uses(int pid, int ticks, int parent, {String state = 'S'}) => write(
    '$proc/$pid/stat',
    '$pid (a) b) $state $parent ${'0 ' * 9}$ticks 0 0 0 20 0\n',
  );

  /// Says that [pid] read so many bytes from the disk.
  void reads(int pid, int bytes) =>
      write('$proc/$pid/io', 'rchar: 1\nread_bytes: $bytes\nwrite_bytes: 0\n');

  /// Gives [pid] two threads that may run on [cpus].
  void addThreads(int pid, Cpus cpus) {
    for (final thread in [pid, pid + 1000]) {
      Directory('$proc/$pid/task/$thread').createSync(recursive: true);
      pinned[thread] = cpus;
    }
  }

  /// Where the two threads of [pid] may run.
  Set<Cpus?> placeOf(int pid) => {pinned[pid], pinned[pid + 1000]};

  /// Says how much the CPUs worked since the start.
  void works(double seconds) => write(
    '$proc/stat',
    'cpu  ${(seconds * kTick).round()} 0 0 999999 5 0 0 0 0 0\n'
        'cpu0 1 1 1 0 0 0 0 0 0 0\n',
  );

  /// Gives the computer a drive whose second part holds all files.
  void addDisk() {
    const line = '22 1 259:2 / / rw - ext4 /dev/nvme0n1p2 rw';
    write('$proc/self/mountinfo', '$line\n');
    const part = 'nvme0/nvme0n1/nvme0n1p2';
    write('$system/devices/$part/partition', '2\n');
    write('$system/devices/$part/dev', '259:2\n');
    write('$system/devices/nvme0/nvme0n1/dev', '259:0\n');
    Directory(blocks).createSync(recursive: true);
    Link('$blocks/259:2').createSync('$system/devices/$part');
    Link('$blocks/259:0').createSync('$system/devices/nvme0/nvme0n1');
  }

  /// Says how warm the drive is.
  void warm(double degrees) => write(
    '$system/devices/nvme0/hwmon0/temp1_input',
    '${(degrees * 1000).round()}\n',
  );

  /// Says how many requests the disk had, their ms, and its busy ms.
  void asks(int asked, int waited, int busy) => write(
    '$system/devices/nvme0/nvme0n1/stat',
    '$asked 0 0 $waited 0 0 0 0 0 $busy 0\n',
  );

  /// Gives the computer 12 cores with two threads each, in two halves.
  void addCpus() {
    for (var n = 0; n < 24; n++) {
      final core = n % 12;
      final half = core < 6 ? '0-5,12-17' : '6-11,18-23';
      write(
        '$cpus/cpu$n/topology/thread_siblings_list',
        '$core,${core + 12}\n',
      );
      write('$cpus/cpu$n/cache/index3/shared_cpu_list', '$half\n');
    }
  }

  /// Leaves these CPUs to the programs of kuhy, as a game does.
  void allow(String list) => tell('', 'cpuset.cpus.effective', '$list\n');
}

/// Finds every build in the repo [repo].
class FakeHeavy extends HeavyBuilds {
  new(super.env, [this.repo = 'kuhyx/demo']);

  String? repo;

  @override
  Future<String?> repoIn(String folder) async => repo;

  @override
  Future<String?> git(String folder, List<String> words) async => '';
}
