/// Lends a step the libraries that the browser of the system misses. Python:
/// `nolimit/lentlibs.py` says why.
library;

import 'dart:io';

import 'package:board/src/places.dart';
import 'package:board/src/process.dart';
import 'package:python_compat/python_compat.dart';

const String _browser = '/usr/lib/chromium/chromium';
const String _packages = '/var/cache/pacman/pkg';
const Duration _limit = Duration(seconds: 20);
final RegExp _missing = pythonRegExp(
  r'^\s*(\S+\.so\S*) => not found',
  multiLine: true,
);

/// Finds old libraries in the packages that pacman kept.
class LentLibraries {
  /// For [browser], from the files in [packages].
  const new(this.env, {this.browser = _browser, this.packages = _packages});

  /// The environment.
  final Map<String, String> env;

  /// The program that misses them.
  final String browser;

  /// The folder of the kept packages.
  final String packages;

  String get _folder => '${runRoot(env)}/lent-libs';

  /// The names that [program] needs and the system does not have.
  Future<List<String>> missing(String program) async {
    if (!isFile(program)) return const [];
    final done = await capture(
      ['ldd', program],
      env: {...env, 'LC_ALL': 'C'},
      limit: _limit,
    );
    return {
      for (final hit in _missing.allMatches(done?.out ?? '')) hit.group(1)!,
    }.toList()..sort(compareByCodePoint);
  }

  /// Copies [name] from the newest package that has it; says if one had.
  Future<bool> _fetch(String name) async {
    final stem = name.replaceFirst(RegExp('^lib'), '').split('.so').first;
    final isPackage = RegExp('^${RegExp.escape(stem)}-[0-9].*\\.pkg\\.tar\\.');
    final found = [
      if (Directory(packages).existsSync())
        for (final entry in Directory(packages).listSync())
          if (isPackage.hasMatch(nameOf(entry.path)) &&
              !entry.path.endsWith('.sig'))
            (entry.path, entry.statSync().modified),
    ]..sort((a, b) => b.$2.compareTo(a.$2));
    Directory(_folder).createSync(recursive: true);
    for (final (package, _) in found) {
      final isHere = await withTemp(env, inside: _folder, (folder) async {
        await capture(
          [
            ...['bsdtar', '-xf', package, '-C', folder],
            ...['--include', 'usr/lib/$name*'],
          ],
          env: env,
          limit: _limit,
        );
        // A link to the file with the full version.
        final library = File('$folder/usr/lib/$name');
        if (!library.existsSync()) return false;
        File(library.resolveSymbolicLinksSync()).renameSync('$_folder/$name');
        return true;
      });
      if (isHere) return true;
    }
    return false;
  }

  /// The names that let the browser start; empty when it misses nothing that
  /// is here.
  Future<Map<String, String>> names() async {
    var hasOne = false;
    try {
      for (final name in await missing(browser)) {
        if (isFile('$_folder/$name') || await _fetch(name)) hasOne = true;
      }
    } on FileSystemException {
      return const {};
    } on ProcessException {
      return const {};
    }
    final before = env['LD_LIBRARY_PATH'] ?? '';
    return {
      if (hasOne)
        'LD_LIBRARY_PATH': before.isEmpty ? _folder : '$_folder:$before',
    };
  }
}
