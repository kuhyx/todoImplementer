/// Shows a repo and its pub packages to `flutter` at paths that are the same in
/// every worktree and for every version. Python: `runner/flutter_view.py`.
///
/// The compiler throws a whole seed (`warm.dart`) away when one package lies at
/// another path than before (1b05a45d). In the view `flutter-view/repo` is the
/// repo, and `flutter-view/packages/<name>` is each package from elsewhere.
/// Only the command sees them: they are mounts in a namespace of its own, which
/// needs no rights. The compiler compares the files by what they hold.
library;

import 'dart:convert';
import 'dart:io';

import 'package:path/path.dart' as p;
import 'package:session_tools/src/flutter/runs.dart';
import 'package:session_tools/src/flutter/testers.dart';
import 'package:session_tools/src/system.dart';

const String _config = '.dart_tool/package_config.json';

/// The path in a URI of a package config, also of a relative one.
String pathOf(String uri) => Uri.decodeComponent(Uri.parse(uri).path);

/// What a `flutter` that starts in the current folder gets to see.
class View {
  new _(
    this._folder,
    this._repo,
    this._top,
    this._flutter,
    this._listed,
    this.packages,
  );

  /// Lays it out; null when the package has no full config or lies in no repo.
  /// The view is beside the other files of the board, in [folder].
  static View? layOut(String folder) {
    final here = Directory.current.path;
    final repo = _repoOf(here);
    final top = p.join(Directory(folder).resolveSymbolicLinksSync(), _name);
    final Object? config;
    try {
      config = jsonDecode(File(_config).readAsStringSync());
    } on Exception {
      return null;
    }
    if (repo == null) return null;
    if (config case {
      'flutterRoot': final String root,
      'packages': final List<Object?> listed,
    }) {
      final sdk = '${root.replaceFirst(RegExp(r'/+$'), '')}/';
      final packages = <String, String>{};
      for (final package in listed) {
        if (package is! Map<String, Object?>) return null;
        final {'name': name, 'rootUri': uri} = package;
        if (name is! String || uri is! String) return null;
        // The version of the SDK is part of the seed's key.
        if (uri.startsWith(sdk)) continue;
        final real = p.normalize(p.join(here, '.dart_tool', pathOf(uri)));
        final String seen;
        if (real == repo || p.isWithin(repo, real)) {
          seen = p.normalize(p.join(top, 'repo', p.relative(real, from: repo)));
        } else {
          seen = p.join(top, 'packages', name);
          packages[name] = real;
        }
        package['rootUri'] = '${Uri.file(seen)}';
      }
      return View._(
        folder,
        repo,
        top,
        pathOf(root),
        jsonEncode(config),
        packages,
      );
    }
    return null;
  }

  static const String _name = 'flutter-view';

  final String _folder;
  final String _repo;
  final String _top;
  final String _flutter;
  final String _listed;

  /// The folders of the packages from outside the repo.
  final Map<String, String> packages;

  /// The current folder in the view.
  String get here => p.normalize(
    p.join(_top, 'repo', p.relative(Directory.current.path, from: _repo)),
  );

  /// Where flutter looks for its tester.
  String get tester => p.join(_flutter, kEngine, 'flutter_tester');

  /// Whether this PC lets a plain user do that.
  bool get works {
    final [program, ...words] = [...before, 'true'];
    return Process.runSync(program, words).exitCode == 0;
  }

  /// The words before a command that run it in the view.
  List<String> get before => [
    // A plain user may mount as the root of a namespace.
    ...['/usr/bin/unshare', '--map-root-user', '--mount'],
    ...[Platform.resolvedExecutable, 'view', _folder],
    ...['${getuid()}', '${getgid()}'],
  ];

  /// Becomes [command] in the view, for the user and group of [ids].
  Never enter(List<String> ids, List<String> command) {
    final inside = here;
    Directory(_top).createSync();
    mountEmpty(_top);
    Directory('$_top/repo').createSync();
    bind(_repo, '$_top/repo', deep: true);
    Directory('$_top/packages').createSync();
    for (final MapEntry(key: name, value: real) in packages.entries) {
      Link('$_top/packages/$name').createSync(real);
    }
    final listed = '$_top/package_config.json';
    File(listed).writeAsStringSync(_listed);
    // flutter runs `pub get` by its age.
    Process.runSync('/usr/bin/touch', ['-r', _config, listed]);
    bind(listed, '$inside/$_config');
    if (Platform.environment.containsKey(kShares)) _standIn();
    Directory.current = inside;
    final [user, group] = ids;
    turnInto(
      [
        ...['/usr/bin/unshare', '--user', '--map-user=$user'],
        ...['--map-group=$group', ...command],
      ],
      environment: {'PWD': inside},
    );
  }

  /// Puts `flutter_run tester` where the tester is.
  void _standIn() {
    // The real tester, as deep in a folder as in the SDK: a test finds the
    // fonts of the SDK from the program that it runs in.
    final cache = '$_top/sdk/bin/cache';
    Directory(cache).createSync(recursive: true);
    bind(p.join(_flutter, 'bin/cache'), cache, deep: true);
    final stub = File('$_top/flutter_tester')
      ..writeAsStringSync(
        "#!/bin/sh\nexec '${Platform.resolvedExecutable}' tester "
        "'$_top/sdk/$kEngine/flutter_tester' \"\$@\"\n",
      );
    Process.runSync('/usr/bin/chmod', ['755', stub.path]);
    bind(stub.path, tester);
  }

  /// Puts the real paths back into what a command in the view printed.
  String real(String text) {
    // The path in an error can be relative.
    final inside = RegExp(
      '(?:${RegExp.escape(_top)}/|(?:\\.\\./)+)packages/(\\w+)',
    );
    return text
        .replaceAll('$_top/repo', _repo)
        .replaceAllMapped(inside, (m) => packages[m[1]] ?? m[0]!);
  }
}

String? _repoOf(String here) {
  for (var at = here; ; at = p.dirname(at)) {
    if (FileSystemEntity.typeSync('$at/.git') != .notFound) return at;
    if (at == p.dirname(at)) return null;
  }
}
