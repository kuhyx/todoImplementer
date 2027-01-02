/// What a wide search leaves out. Python: `runner/search.py`.
library;

/// The folders that nobody looks for.
const List<String> kJunk = [
  ...['node_modules', '.git', 'build', '.dart_tool', '.gradle', '.cache'],
  ...['.pub-cache', '__pycache__', '.venv', 'site-packages', '.cargo'],
  ...['.pyenv', '.pnpm-store', '.npm', '.m2', '.nuget'],
  // Old copies of repos in ~/data: most of the folders below home.
  'claude-scratch',
];
const List<String> _system = [
  ...['/proc', '/sys', '/dev', '/run', '/var/lib/docker', '/var/cache'],
];

// These files are in `build`.
final RegExp _built = RegExp(r'\.(apk|aab|jar|so|wasm)\b');

// A `-maxdepth` up to this is cheap.
const int _shallow = 3;

// The short options of grep up to the first one that takes a value.
final RegExp _short = RegExp('^-([^efmABCdD]*)([efmABCdD]?)(.*)', dotAll: true);
const Set<String> _valued = {
  ...{'--regexp', '--file', '--max-count'},
  ...{'--include', '--exclude', '--exclude-dir'},
};
const Set<String> _links = {'-H', '-L', '-P'};
const Set<String> _actions = {
  ...{'-print', '-print0', '-printf', '-fprint', '-fprint0', '-fprintf'},
  ...{'-ls', '-fls', '-exec', '-execdir', '-ok', '-okdir', '-delete', '-quit'},
};

// The options of `find` for the whole search, with the number of values.
const Map<String, int> _global = {
  ...{'-maxdepth': 1, '-mindepth': 1, '-regextype': 1},
  ...{'-xdev': 0, '-mount': 0, '-noleaf': 0},
};

/// The folder [path] as seen from [current], with no link followed.
String _absolute(String path, String current) {
  final parts = <String>[];
  for (final part in (path.startsWith('/') ? path : '$current/$path').split(
    '/',
  )) {
    if (part == '..') {
      if (parts.isNotEmpty) parts.removeLast();
    } else if (part.isNotEmpty && part != '.') {
      parts.add(part);
    }
  }
  return '/${parts.join('/')}';
}

/// One `find` or `grep` of a session.
class Search {
  /// Reads the [words] after the name of [tool].
  new(this.tool, this.words, {required this.home, required this.current});

  /// `find` or `grep`.
  final String tool;

  /// The command without its name.
  final List<String> words;

  /// The home folder.
  final String home;

  /// The folder that the command runs in.
  final String current;

  /// Where the search starts; nowhere for a `grep` that is not recursive.
  late final List<String> roots = tool == 'find' ? _findRoots() : _grepRoots();

  List<String> _findRoots() => words
      .skipWhile(_links.contains)
      .takeWhile(
        (word) =>
            !word.startsWith('-') && !const {'(', '!', ')', ','}.contains(word),
      )
      .toList();

  List<String> _grepRoots() {
    final plain = <String>[];
    var recursive = false;
    var pattern = false;
    var skip = false;
    for (final (at, word) in words.indexed) {
      if (skip) {
        skip = false;
      } else if (word == '--') {
        plain.addAll(words.skip(at + 1));
        break;
      } else if (word.startsWith('--')) {
        recursive |= word == '--recursive' || word == '--dereference-recursive';
        pattern |= word.startsWith('--regexp') || word.startsWith('--file');
        skip = _valued.contains(word);
      } else if (word.startsWith('-') && word.length > 1) {
        final parts = _short.firstMatch(word)!;
        final valued = parts[2]!;
        recursive |= parts[1]!.contains(RegExp('[rR]'));
        pattern |= valued == 'e' || valued == 'f';
        skip = valued.isNotEmpty && parts[3]!.isEmpty;
      } else {
        plain.add(word);
      }
    }
    if (!recursive) return const [];
    return pattern ? plain : plain.skip(1).toList();
  }

  /// Whether it goes through a wide folder from the top down.
  bool get isWide {
    final at = words.indexOf('-maxdepth');
    if (at >= 0 && at + 1 < words.length) {
      final depth = int.tryParse(words[at + 1]);
      if (depth != null && depth >= 0 && depth <= _shallow) return false;
    }
    final wide = {
      ...['/', '/home', '/var', home],
      for (final name in [
        ...['src', '.cache', '.claude', '.local', '.local/share'],
        ...['.cache/todoImplementer', '.claude/projects'],
      ])
        '$home/$name',
    };
    return roots.any((root) => wide.contains(_absolute(root, current)));
  }

  /// What it asks for: all but its start and what it leaves out itself.
  String get _asked {
    final kept = <String>[];
    var leftOut = false;
    for (final (at, word) in words.indexed) {
      final before = at > 0 ? words[at - 1] : '';
      if (word == '-not' || word == '!') {
        leftOut = true;
      } else if (roots.contains(word) ||
          before == '--exclude-dir' ||
          word.startsWith('--exclude-dir')) {
        continue;
      } else if (!word.startsWith('-') || word.startsWith('--')) {
        if (!leftOut) kept.add(word);
        leftOut = false;
      }
    }
    return kept.join('\n');
  }

  /// The names of the folders to skip.
  ///
  /// None for a `find` that deletes, goes depth first or skips by itself.
  List<String> get skipped {
    const own = {'-delete', '-depth', '-d', '-prune'};
    if (tool == 'find' && words.any(own.contains)) return const [];
    final asked = _asked;
    final starts = {
      for (final root in roots) _absolute(root, current).split('/').last,
    };
    bool isAsked(String name) =>
        starts.contains(name) ||
        (name == 'build' && _built.hasMatch(asked)) ||
        RegExp('(?<![\\w.-])${RegExp.escape(name)}(?![\\w-])').hasMatch(asked);
    return [
      for (final name in kJunk)
        if (!isAsked(name)) name,
    ];
  }

  /// The words that make it skip the folders [names].
  List<String> without(List<String> names) {
    if (tool == 'grep') {
      return [for (final name in names) '--exclude-dir=$name', ...words];
    }
    final first = words.where(_links.contains).length + roots.length;
    final tests = [
      for (final name in names) ...['-o', '-name', name],
      if (words.take(first).contains('/'))
        for (final path in _system) ...['-o', '-path', path],
    ];
    if (tests.isEmpty) return words;
    // `find` wants the options for the whole search before its tests.
    final options = <String>[];
    final rest = <String>[];
    for (var at = first; at < words.length;) {
      final values = _global[words[at]];
      final next = at + 1 + (values ?? 0);
      (values == null ? rest : options).addAll(words.take(next).skip(at));
      at = next;
    }
    return [
      ...words.take(first),
      ...options,
      ...['-type', 'd', '(', ...tests.skip(1), ')', '-prune', '-o'],
      if (rest.isNotEmpty) ...['(', ...rest, ')'],
      // Beside `-prune -o`, `find` does not print by itself.
      if (!rest.any(_actions.contains)) '-print',
    ];
  }
}
