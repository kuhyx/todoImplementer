/// Runs a big `flutter test --experimental-faster-testing` as several testers
/// side by side. Python: `runner/flutter_parts.py`.
///
/// In that mode one tester runs every test file on one thread (1b05a45d). So a
/// suite of many files is cut. A smaller one runs as it is, in a build dir of
/// its own.
///
/// A coverage run cannot use that mode. In a package that asks for it, one
/// generated file calls the `main()` of every test file (2637d18d). A big suite
/// gets one such file per part, and one flutter tests them side by side.
/// `DOCS-turns-builds-speed.md` tells the rest.
library;

import 'dart:async';
import 'dart:io';
import 'dart:math';

import 'package:path/path.dart' as p;
import 'package:session_tools/src/flutter/bundle.dart';
import 'package:session_tools/src/flutter/checked.dart';
import 'package:session_tools/src/flutter/dealing.dart';
import 'package:session_tools/src/flutter/lcov.dart';
import 'package:session_tools/src/flutter/pick.dart';
import 'package:session_tools/src/flutter/report.dart';
import 'package:session_tools/src/flutter/room.dart';
import 'package:session_tools/src/flutter/runs.dart';
import 'package:session_tools/src/flutter/testers.dart';
import 'package:session_tools/src/flutter/view.dart';
import 'package:session_tools/src/flutter/warm.dart';
import 'package:session_tools/src/system.dart';

// The lines of a package for this program, in its `dart_test.yaml`.
final RegExp _filesPerPart = RegExp(
  r'^# buildlock: files-per-part=([1-9]\d*)$',
  multiLine: true,
);
final RegExp _bundled = RegExp(
  r'^# buildlock: one-bundle-coverage$',
  multiLine: true,
);
final RegExp _unbundled = RegExp(
  r'^# buildlock: coverage-parts$',
  multiLine: true,
);

// One compile, one tester; `buildlock.sh` adds it.
const String _fast = '--experimental-faster-testing';
const int _usualFiles = 40;
const int _maxParts = 4;

// MB. The Python side of the build queue has the same numbers
// (`runner/flutter_parts.py`).
const int _partSize = 2500;
const int _compilerSize = 2000;
const int _testerSize = 650;
const int _suiteSize = 900;

String _asked() {
  final file = File('dart_test.yaml');
  return file.existsSync() ? file.readAsStringSync() : '';
}

/// Whether `pub get` is due: the parts must not all run it at once.
bool _isStale() {
  final config = File('.dart_tool/package_config.json');
  if (!config.existsSync()) return true;
  final made = config.lastModifiedSync();
  return ['pubspec.yaml', 'pubspec.lock']
      .map(File.new)
      .any(
        (file) => file.existsSync() && file.lastModifiedSync().isAfter(made),
      );
}

/// Becomes [command] in a build dir of its own. In the faster mode
/// `flutter_run checked` watches it.
Never _runWhole(List<String> command) {
  final build = claim(1).single;
  final own = Platform.resolvedExecutable;
  turnInto(
    // (the number of the lock's file: flutter itself must not keep it)
    command.contains(_fast)
        ? [own, 'checked', '${build.lock}', ...command]
        : command,
    environment: settings(build.number),
  );
}

/// Runs [command] in parts when it has enough files, as one program each for
/// coverage, else as it is. The seeds and the view are in [folder].
Future<int> runParts(String folder, List<String> command) async {
  final at = command.indexOf('test') + 1;
  final words = command.sublist(at);
  final before = command.sublist(0, at);
  bool has(List<String> names) =>
      words.any((word) => names.any(word.startsWith));
  final split = pick(words);
  final files = split?.files ?? const [];
  final asked = _asked();
  final hasCoverage = has(['--coverage']);
  // A test's name starts with its file's in a generated file. So a plain run
  // that picks by name goes without one.
  final isNamed = has(['--name', '--plain-name']);
  var isBundled =
      !_unbundled.hasMatch(asked) &&
      (hasCoverage || (_bundled.hasMatch(asked) && !isNamed));
  final size = _filesPerPart.firstMatch(asked)?[1];
  var parts = min(
    _maxParts,
    files.length ~/ (size == null ? _usualFiles : int.parse(size)),
  );
  // `lcov.dart` knows the counts of lines only.
  if (has(['--branch-coverage', '--merge-coverage'])) parts = 0;
  final sorted = isBundled
      ? sortOut(files)
      : (sets: const <List<String>>[], apart: const <String>[]);
  final (:sets, :apart) = sorted;
  if (isBundled && (hasCoverage || parts > 1)) {
    // Files that need a program of their own run beside the generated ones, in
    // the same flutter run. A plain run with such files is better off in the
    // faster mode, which takes them all.
    final fits =
        sets.isNotEmpty && (hasCoverage || (sets.length == 1 && apart.isEmpty));
    if (hasCoverage && (split == null || !fits || parts < 2)) {
      turnInto(
        split != null && fits
            ? [
                ...before,
                ...split.options,
                ...sets.map((s) => bundle(s)!),
                ...apart,
              ]
            : command,
      );
    }
    isBundled = fits;
  }
  final mayShare = parts > 1 && !isBundled && command.contains(_fast);
  final laidOut = mayShare ? View.layOut(folder) : null;
  final view = laidOut != null && laidOut.works ? laidOut : null;
  // One flutter, with a tester per part.
  final isShared = view != null && File(view.tester).existsSync();
  if (parts > 2) {
    // Two at least: one run of a big suite takes longer than a card's 60 s.
    final free = ownRoom();
    final fit = isBundled || isShared
        ? (free - _compilerSize) ~/ (isBundled ? _testerSize : _suiteSize)
        : free ~/ _partSize;
    parts = min(parts, max(2, fit));
  }
  if (split == null || parts < 2) {
    final leaves =
        command.contains(_fast) &&
        split != null &&
        split.leftOut &&
        files.isNotEmpty;
    _runWhole(leaves ? [...before, ...split.options, ...files] : command);
  }
  if (!split.options.contains('--no-pub') && _isStale()) {
    final got = await (await start([
      ...before.take(at - 1),
      ...['pub', 'get'],
    ])).ended;
    if (got != 0) return got;
  }
  final temporary = Directory.systemTemp.createTempSync('flutter-parts-');
  final runs = <Run>[];
  void cleanUp() {
    if (temporary.existsSync()) temporary.deleteSync(recursive: true);
  }

  passSignals(runs, cleanUp: cleanUp);
  try {
    var options = split.options;
    var shares = deal(files, parts);
    if (isBundled) {
      // One compiler for all of them, which builds what they share once.
      options = options.where((word) => word != _fast).toList();
      shares = [
        [
          for (final dealt in deal(sets.first, parts))
            if (dealt.isNotEmpty) bundle(dealt) ?? dealt.first,
          for (final set in sets.skip(1)) bundle(set)!,
          ...apart,
        ],
      ];
    } else if (isShared) {
      handOut(temporary.path, [
        for (final share in shares)
          [for (final file in share) p.join(view.here, file)],
      ]);
      shares = [files];
    }
    return await _run(
      (
        folder: folder,
        temporary: temporary.path,
        before: before,
        options: options,
        shares: shares,
        // One at a time (the last width wins): the files of a part share one
        // thread, and a test that waits in real time only starves beside
        // others.
        width: isBundled ? parts : 1,
        parts: parts,
        hasCoverage: hasCoverage,
      ),
      runs,
      view,
      isShared: isShared,
    );
  } finally {
    cleanUp();
  }
}

typedef _Plan = ({
  String folder,
  String temporary,
  List<String> before,
  List<String> options,
  List<List<String>> shares,
  int width,
  int parts,
  bool hasCoverage,
});

Future<int> _run(
  _Plan plan,
  List<Run> runs,
  View? view, {
  required bool isShared,
}) async {
  final (
    :options,
    :shares,
    :temporary,
    folder: _,
    before: _,
    width: _,
    parts: _,
    hasCoverage: _,
  ) = plan;
  final isFast = options.contains(_fast);
  final builds = claim(shares.length);
  for (final build in builds) {
    keepPrivate(build.lock);
  }
  final folders = [for (final build in builds) folderOf(build.number)];
  final seeds = Seeds(
    plan.folder,
    folders,
    options,
    runs,
    isFast: isFast,
    view: view,
  );
  final program = isShared
      ? OneProgram(folders.first, runs, seeds.second)
      : null;
  final outs = [
    for (var part = 0; part < shares.length; part++) '$temporary/flutter$part',
  ];
  for (final (part, share) in shares.indexed) {
    runs.add(
      await start(
        [
          ...?view?.before,
          ...plan.before,
          ...options,
          '--concurrency=${plan.width}',
          // (the last path wins)
          if (plan.hasCoverage && shares.length > 1)
            '--coverage-path=${outs[part]}.info',
          ...share,
        ],
        output: outs[part],
        environment: {
          ...settings(builds[part].number),
          if (isShared) kShares: temporary,
        },
      ),
    );
  }
  // They end with the runs. Without them a run only compiles more.
  for (final help in [seeds.look(), ?program?.run()]) {
    unawaited(help.onError<FileSystemException>((_, _) {}));
  }
  var codes = await Future.wait(runs.map((run) => run.ended));
  final written = [
    for (final out in outs)
      if (File('$out.info').existsSync()) '$out.info',
  ];
  if (written.isNotEmpty) addUp(written, coveragePath(options));
  String real(String text) => view?.real(text) ?? text;
  final texts = [for (final out in outs) real(readLoose(out))];
  if (isShared) {
    final all = said(temporary, codes.first);
    codes = all.codes;
    texts.addAll(all.texts.map(real));
  }
  final uncompiled = [for (final text in texts) isFast && isUncompiled(text)];
  codes = [
    for (final (at, code) in codes.indexed)
      if (code == 0 && uncompiled[at]) 1 else code,
  ];
  seeds.finish(codes, texts);
  final all = report(texts, codes, plan.parts);
  stdout.write(all.text);
  if (uncompiled.contains(true)) stdout.writeln(kUncompiled);
  return all.code;
}
