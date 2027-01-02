/// Tests a big suite of the faster mode with several testers on the one program
/// that one `flutter` compiles. Python: `runner/flutter_testers.py`.
///
/// In the view (`view.dart`) `flutter_run tester` stands where the
/// `flutter_tester` of the SDK is. It starts the program once per share of the
/// files, and keeps what each one prints.
///
/// The program of flutter asks the compiled tests which files there are.
/// [OneProgram] puts a choice there. A newer flutter may write another program:
/// then one tester runs all the files.
library;

import 'dart:convert';
import 'dart:io';

import 'package:path/path.dart' as p;
import 'package:session_tools/src/flutter/runs.dart';

/// The folder with a `<n>.files` per tester; `<n>` gets what it prints.
const String kShares = 'TODOIMPL_TESTER_SHARES';

/// Where the tester is in the SDK.
const String kEngine = 'bin/cache/artifacts/engine/linux-x64';

/// The folder in the build dir where flutter writes its programs.
const String kSpawner = 'isolate_spawning_tester';

const String _mine = 'TODOIMPL_TESTER_FILES';
const String _codes = 'codes';
const String _root = 'root_test_isolate_spawner';
const String _child = 'child_test_isolate_spawner';
const String _import = "import 'dart:ffi';\n";
const String _asks = 'testPaths = paths;';
const String _picks =
    '''
final Set<String> mine = io.File(io.Platform.environment['$_mine']!).readAsLinesSync().toSet();
      testPaths = paths.where((String p) => mine.remove(Uri.decodeComponent(Uri.parse(p).path))).toList();
      if (mine.isNotEmpty) {
        io.stderr.writeln('Not compiled: \$mine');
        io.exit(70);
      }''';

/// Changes the [source] of flutter's program so that it takes a share of the
/// files; null when it is another program.
String? withChoice(String source) {
  if (_asks.allMatches(source).length != 1 || !source.contains(_import)) {
    return null;
  }
  return source
      .replaceFirst(_import, "${_import}import 'dart:io' as io;\n")
      .replaceFirst(_asks, _picks);
}

/// Changes flutter's program that starts the tests, and gives its compiler a
/// seed of its own.
class OneProgram {
  /// Clears what an earlier run left in the folder [build]. A file there is
  /// from now on made by [runs].
  ///
  /// The [seed] is a copy of what an earlier run compiled of that program, with
  /// the place where the compiler looks for it.
  new(String build, this.runs, this.seed) : _at = '$build/$kSpawner' {
    for (final name in ['$_root.dart', '$_root.dill', '$_child.dill']) {
      final file = File('$_at/$name');
      if (file.existsSync()) file.deleteSync();
    }
  }

  final String _at;

  /// The runs that write it.
  final List<Run> runs;

  /// The copy, and its place.
  final ({String copy, String place})? seed;

  /// Flutter writes both sources, compiles the tests, then its own program.
  Future<void> run() async {
    final source = File('$_at/$_root.dart');
    var text = '';
    while (!text.endsWith('}\n')) {
      if (!await _wait(source)) return;
      text = source.readAsStringSync();
    }
    final changed = withChoice(text);
    if (changed == null) return;
    File('$_at/$_root.half')
      ..writeAsStringSync(changed)
      ..renameSync(source.path);
    final seed = this.seed;
    // By then the first compiler has read its seed.
    if (seed != null && await _wait(File('$_at/$_child.dill'))) {
      File(seed.copy).renameSync(seed.place);
    }
  }

  Future<bool> _wait(File file) async {
    while (runs.any((run) => run.code == null)) {
      await Future<void>.delayed(const Duration(milliseconds: 30));
      if (file.existsSync()) return true;
    }
    return false;
  }
}

/// Writes the list of files of each tester, by their paths in the view.
void handOut(String folder, List<List<String>> shares) {
  for (final (number, share) in shares.indexed) {
    File('$folder/$number.files')
        .writeAsStringSync(share.map((path) => '$path\n').join());
  }
}

/// What each tester printed, and how flutter (it said [code]) and each of them
/// ended.
({List<String> texts, List<int> codes}) said(String folder, int code) {
  final file = File('$folder/$_codes');
  if (!file.existsSync()) return (texts: [], codes: [code]);
  final codes = (jsonDecode(file.readAsStringSync()) as List<Object?>)
      .cast<int>();
  return (
    texts: [for (var at = 0; at < codes.length; at++) readLoose('$folder/$at')],
    // flutter turns each failure into 1.
    codes: [
      codes.firstWhere((c) => c != 0, orElse: () => code),
      ...codes,
    ],
  );
}

/// The text of a file that may hold broken letters.
String readLoose(String path) =>
    utf8.decode(File(path).readAsBytesSync(), allowMalformed: true);

/// Runs the real [tester] with [words] once per share, side by side.
Future<int> runTesters(String tester, List<String> words) async {
  final folder = Platform.environment[kShares]!;
  final program = latin1.decode(File(words.last).readAsBytesSync());
  if (!program.contains(_mine)) turnInto([tester, ...words]);
  final runs = <Run>[];
  passSignals(runs);
  final lists = [
    for (final file in Directory(folder).listSync())
      if (file.path.endsWith('.files')) file.path,
  ]..sort();
  for (final list in lists) {
    runs.add(
      await start(
        [tester, ...words],
        output: p.withoutExtension(list),
        environment: {_mine: list},
      ),
    );
  }
  final codes = await Future.wait(runs.map((run) => run.ended));
  File('$folder/$_codes').writeAsStringSync(jsonEncode(codes));
  return codes.any((code) => code != 0) ? 1 : 0;
}
