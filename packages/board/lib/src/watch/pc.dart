/// What the kernel says of the PC and its processes, and what it lets us set.
library;

import 'dart:convert';
import 'dart:ffi';
import 'dart:io';

import 'package:board/src/places.dart';
import 'package:board/src/watch/cpus.dart';

@Native<Uint32 Function()>(symbol: 'getuid')
external int _userId();

/// The ticks of the kernel's clock in a second. Linux fixes it for programs.
const int kTick = 100;

/// The slice of all that the board runs.
const String kSlice = 'todoimpl.slice';

/// The slice with the terminals of kuhy, and his programs.
const String kTerminals = 'app.slice';

/// The group of the walks over many files.
const String kWalks = 'todoimpl-walks';

/// The group of what a card computes behind the builds.
const String kCardsBehind = 'todoimpl-behind';

/// The group of the searches through the whole disk.
const String kSearches = 'todoimpl-search';

/// How a thread list of the kernel names an emulator of Android.
const String kEmulator = 'qemu-system';

const String _procs = 'cgroup.procs';
final RegExp _space = RegExp(r'\s+');
final RegExp _digits = RegExp(r'^[0-9]+$');

/// The words of [text].
List<String> wordsOf(String text) =>
    text.split(_space).where((word) => word.isNotEmpty).toList();

/// The PC. Tests give it other folders for [proc] and [system].
class Pc {
  /// The real one, unless the folders are given.
  new({this.proc = '/proc', this.system = '/sys'});

  /// Where the processes are.
  final String proc;

  /// Where the devices and the groups are.
  final String system;

  /// The top of the groups.
  late final String groups = '$system/fs/cgroup';

  /// The folder of the CPUs.
  late final String cpus = '$system/devices/system/cpu';

  /// The disks by their number.
  late final String blocks = '$system/dev/block';

  /// The group of kuhy's systemd.
  late final String manager = () {
    final user = _userId();
    return '$groups/user.slice/user-$user.slice/user@$user.service';
  }();

  /// The group of the board's slice.
  String get slice => '$manager/$kSlice';

  /// The seconds since some moment in the past.
  double get clock => _watch.elapsedMicroseconds / 1e6;
  static final Stopwatch _watch = Stopwatch()..start();

  /// The seconds since 1970.
  double get now => DateTime.now().microsecondsSinceEpoch / 1e6;

  /// The text of [path]; empty when it is gone or not ours to read.
  String read(String path) {
    try {
      return utf8.decode(File(path).readAsBytesSync(), allowMalformed: true);
    } on FileSystemException {
      return '';
    }
  }

  /// The names in the folder [path]; none when it is gone.
  List<String> namesIn(String path) {
    try {
      return [
        for (final entry in Directory(path).listSync(followLinks: false))
          nameOf(entry.path),
      ];
    } on FileSystemException {
      return const [];
    }
  }

  /// The folders in the folder [path]; none when it is gone.
  List<String> foldersIn(String path) {
    try {
      return [
        for (final entry in Directory(path).listSync(followLinks: false))
          if (entry is Directory) nameOf(entry.path),
      ];
    } on FileSystemException {
      return const [];
    }
  }

  /// Gives the kernel [text] through its file [path]. It says why not with a
  /// [FileSystemException]. Some of these files cannot be read.
  void put(String path, String text) =>
      File(path).writeAsStringSync(text, mode: FileMode.writeOnly);

  /// Sends [signal] to [pid]; false when it is gone.
  bool signal(int pid, ProcessSignal signal) => Process.killPid(pid, signal);

  /// Waits without doing anything else.
  void rest(Duration time) => sleep(time);

  /// Where [thread] may run; null when it is gone.
  Cpus? affinity(int thread) => affinityOf(thread);

  /// Lets [thread] run on [cpus] only.
  void setAffinity(int thread, Cpus cpus) => setAffinityOf(thread, cpus);

  /// All processes.
  Iterable<int> get pids =>
      namesIn(proc).where(_digits.hasMatch).map(int.parse);

  /// The file [name] of [pid].
  String of(int pid, String name) => read('$proc/$pid/$name');

  /// The threads of [pid].
  Iterable<int> threads(int pid) =>
      namesIn('$proc/$pid/task').map(int.tryParse).nonNulls;

  /// What `stat` says of [pid] after its name: the state, the parent, ...
  List<String> stat(int pid) {
    final text = of(pid, 'stat');
    return wordsOf(text.substring(text.lastIndexOf(')') + 1));
  }

  /// The parent of [pid]; 0 when it is gone.
  int parent(int pid) => int.tryParse(stat(pid).elementAtOrNull(1) ?? '') ?? 0;

  /// The processes above [pid], the nearest first.
  Iterable<int> above(int pid) sync* {
    for (var at = parent(pid); at > 1; at = parent(at)) {
      yield at;
    }
  }

  /// The clock ticks that [fields] of a `stat` count; 0 when it is gone.
  static int ticks(List<String> fields, {bool withChildren = true}) {
    final end = withChildren ? 15 : 13; // utime stime cutime cstime
    return fields.length > 15
        ? fields.sublist(11, end).map(int.parse).fold(0, (a, b) => a + b)
        : 0;
  }

  /// The kernel's name of [pid].
  String comm(int pid) => of(pid, 'comm').trim();

  /// The words of the command of [pid].
  List<String> command(int pid) => of(pid, 'cmdline').split('\x00');

  /// The name of the program that [pid] runs.
  String program(int pid) => nameOf(command(pid).first);

  /// Whether [pid] is a session of Claude.
  bool isSession(int pid) => program(pid) == 'claude';

  /// Whether [pid] is an emulator of Android.
  bool isEmulator(int pid) => comm(pid).startsWith(kEmulator);

  /// Whether a process with this [parent] outlived the one that started it.
  bool isOrphan(int parent) => comm(parent) == 'systemd';

  /// [root] and all below it.
  List<int> tree(int root) {
    final found = <int>[];
    final left = [root];
    while (left.isNotEmpty) {
      final pid = left.removeLast();
      found.add(pid);
      for (final thread in threads(pid)) {
        final kids = read('$proc/$pid/task/$thread/children');
        left.addAll(wordsOf(kids).map(int.parse));
      }
    }
    return found;
  }

  /// The group of [pid], from the top: `/user.slice/...`; null when it is gone.
  String? group(int pid) {
    for (final line in of(pid, 'cgroup').split('\n')) {
      if (line.startsWith('0::')) return line.substring(3).trim();
    }
    return null;
  }

  /// The name of the group right below the board's slice that [pid] is in.
  String? inSlice(int pid) {
    final names = (group(pid) ?? '').split('/');
    final at = names.indexOf(kSlice);
    return at < 0 ? null : names.elementAtOrNull(at + 1);
  }

  /// The processes in the group [folder], not those in groups below it.
  List<int> members(String folder) =>
      wordsOf(read('$folder/$_procs')).map(int.parse).toList();

  /// Puts [pid] into the group [folder].
  void move(int pid, String folder) => put('$folder/$_procs', '$pid\n');
}

/// The number after [name] and [mark] in the first line of [text] that starts
/// with [name]; null when there is none.
int? countIn(String text, String name, String mark) {
  for (final line in text.split('\n')) {
    if (!line.startsWith(name)) continue;
    final at = line.indexOf(mark);
    final word = at < 0 ? '' : line.substring(at + mark.length).trim();
    return _digits.hasMatch(word) ? int.parse(word) : null;
  }
  return null;
}

/// The numbers of a file with lines like `name 12`.
Map<String, int> numbersIn(String text) => {
  for (final line in text.split('\n'))
    if (wordsOf(line) case [final name, final number])
      name: ?int.tryParse(number),
};
