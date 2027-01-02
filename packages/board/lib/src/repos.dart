/// Where the clone of a repo is.
library;

import 'dart:io';

import 'package:board/src/files.dart';
import 'package:board/src/text.dart';
import 'package:python_compat/python_compat.dart';

const String _owner = 'kuhyx';
final RegExp _origin = pythonRegExp(
  r'\[remote "origin"\][^\[]*?^\s*url\s*=\s*(\S+)',
  multiLine: true,
);
final RegExp _slug = pythonRegExp(r'[/:]([^/:\s]+)/([^/\s]+?)(?:\.git)?/?$');

/// Finds clones in the folders that [env] names.
class Repos {
  /// With the `HOME` and the `TODOIMPL_*` names of [env].
  const new(this.env);

  /// The environment.
  final Map<String, String> env;

  String get _home => env['HOME'] ?? '/';

  String get _source => switch (env['TODOIMPL_SRC']) {
    null || '' => '$_home/src',
    final given => given,
  };

  /// The clone of [repo]; null when there is none.
  ///
  /// The order: the file of fixed places, `SOURCE/NAME`, then any clone with
  /// this origin in the known folders.
  String? cloneOf(String repo) {
    if (repo.isEmpty) return null;
    final full = repo.contains('/') ? repo : '$_owner/$repo';
    final found = _pathOf(full);
    final isOurs = full.startsWith('$_owner/');
    return _hasGit(found) && (isOurs || _originOf(found) == full.toLowerCase())
        ? found
        : null;
  }

  String _pathOf(String full) {
    final direct = '$_source/${full.substring(full.lastIndexOf('/') + 1)}';
    final pinned = _pinned(full);
    if (pinned != null) return pinned;
    if (FileSystemEntity.typeSync(direct) != .notFound) {
      final url = _originUrl(direct);
      if (url == null || _originOf(direct) == full.toLowerCase()) {
        return direct;
      }
    }
    return _search(full.toLowerCase()) ?? direct;
  }

  String? _pinned(String full) {
    final given = env['TODOIMPL_REPO_PATHS'] ?? '';
    final table = readJson(
      given.isNotEmpty
          ? given
          : '$_home/.config/todoImplementer/repo-paths.json',
    );
    final where = table is Map<String, Object?> ? table[full] : null;
    if (where is! String) return null;
    final path = where == '~' || where.startsWith('~/')
        ? '$_home${where.substring(1)}'
        : where;
    return FileSystemEntity.isDirectorySync(path) ? path : null;
  }

  String? _search(String origin) {
    final given = env['TODOIMPL_REPO_ROOTS'];
    final thesis = '$_home/praca_magisterska';
    final singles =
        given?.split(':').where((part) => part.isNotEmpty).toList() ??
        ['$_home/.claude', thesis];
    final parents = given == null
        ? [_source, '$_source/testsAndMisc', thesis]
        : [_source, ...singles];
    for (final clone in parents.expand(_folders).followedBy(singles)) {
      if (_originOf(clone) == origin) return clone;
    }
    return null;
  }
}

List<String> _folders(String parent) {
  try {
    return [
      for (final entry in Directory(parent).listSync())
        if (FileSystemEntity.isDirectorySync(entry.path)) entry.path,
    ]..sort(compareByCodePoint);
  } on FileSystemException {
    return const [];
  }
}

bool _hasGit(String clone) =>
    FileSystemEntity.typeSync('$clone/.git') != .notFound;

String? _originUrl(String clone) {
  final config = pythonReadText('$clone/.git/config');
  final found = config == null ? null : _origin.firstMatch(config);
  return found == null ? null : withoutEnd(found.group(1)!, '.git');
}

/// The origin as `owner/name` in small letters.
String? _originOf(String clone) {
  final url = _originUrl(clone);
  final found = url == null ? null : _slug.firstMatch(url);
  return found == null
      ? null
      : '${found.group(1)}/${found.group(2)}'.toLowerCase();
}
