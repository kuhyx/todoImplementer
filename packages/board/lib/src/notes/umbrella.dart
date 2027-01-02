/// The umbrella note: one note that holds many tasks (DOCS-umbrella.md).
library;

import 'package:board/src/text.dart';
import 'package:python_compat/python_compat.dart';

const String _repo = r'[A-Za-z0-9][\w.-]*/[\w.-]+';
const String _label = r'\((?P<key>[A-Za-z0-9]{8}(?:-\d+)?)\)\s*$';
const String _every = 'Every repo:';
final RegExp _marker = pythonRegExp(
  r'^Umbrella:\s*per-repo\s*$',
  ignoreCase: true,
);
final RegExp _tier = pythonRegExp(r'^Tier:\s*(\S+)\s*$', ignoreCase: true);
final RegExp _head = pythonRegExp('^## (?:\\[x\\] )?(?P<repo>$_repo) $_label');
final RegExp _box = pythonRegExp(
  '^- \\[(?P<mark>[ xX-])\\] (?P<repo>$_repo) $_label',
);
final RegExp _scan = pythonRegExp(
  r'Scan[^:\n]*:\s*(\d+)\s+items?',
  ignoreCase: true,
);
final RegExp _check = pythonRegExp(
  r'^(?:member )?done_check:\s*`?(.*?)`?\s*$',
  ignoreCase: true,
);

String _cid(String key, int occ) => key.contains('-') ? key : '$key-$occ';

/// One task of an umbrella.
class Child {
  /// What its box and its section say.
  const new({
    required this.key,
    required this.occ,
    required this.repo,
    required this.index,
    required this.text,
    required this.title,
    required this.scan,
    required this.doneCheck,
    required this.done,
    required this.cid,
    required this.dropped,
  });

  /// The id of the note it came from.
  final String key;

  /// How many boxes before it have the same [key].
  final int occ;

  /// `owner/name`.
  final String repo;

  /// Its place in the umbrella.
  final int index;

  /// The whole text of its task.
  final String text;

  /// The first line of [text].
  final String title;

  /// The number of its `Scan ...: N items` line.
  final int? scan;

  /// Its `done_check:` line.
  final String? doneCheck;

  /// Its box is not open.
  final bool done;

  /// The id of its run: `<umbrella>-<index + 1>`.
  final String cid;

  /// Its box is `[-]`.
  final bool dropped;

  /// The label of its box.
  String get label => _cid(key, occ);
}

/// The lines of a note, and which of them are outside a code fence.
class _Lines {
  new(String body) : all = body.split('\n') {
    var fenced = false;
    for (final line in all) {
      final fence = stripLeft(line).startsWith('```');
      if (fence) fenced = !fenced;
      open.add(!fence && !fenced);
    }
    final head = Iterable<int>.generate(all.length)
        .where((i) => open[i] && all[i].startsWith('## '));
    end = head.firstOrNull ?? all.length;
  }

  final List<String> all;
  final List<bool> open = [];

  /// Where the first section starts.
  late final int end;

  Iterable<(int, RegExpMatch)> header(RegExp pattern) sync* {
    for (var i = 0; i < end; i++) {
      if (!open[i]) continue;
      final found = pattern.matchAsPrefix(pythonStrip(all[i]));
      if (found != null) yield (i, found as RegExpMatch);
    }
  }

  List<(int, RegExpMatch)> get heads => [
    for (final (i, line) in all.indexed)
      if (open[i])
        if (_head.matchAsPrefix(line) case final RegExpMatch found) (i, found),
  ];
}

/// Whether the top of the note has the line `Umbrella: per-repo`.
bool isUmbrella(String body) => _Lines(body).header(_marker).isNotEmpty;

/// The `Tier:` of the note, in small letters.
String? tier(String body) =>
    _Lines(body).header(_tier).firstOrNull?.$2.group(1)!.toLowerCase();

/// The smallest `Scan ...: N items` in [text].
int? scanSize(String text) => _scan
    .allMatches(text)
    .map((found) => int.parse(found.group(1)!))
    .fold<int?>(null, (least, n) => least == null || n < least ? n : least);

String _title(String text, String repo) {
  final first = text
      .split('\n')
      .map(pythonStrip)
      .where((line) => line.isNotEmpty)
      .firstOrNull;
  final title = pythonStrip((first ?? '').replaceFirst(RegExp('^#+'), ''));
  return title.isEmpty ? repo : title;
}

/// Each box at the top of the note; the mark of an open one is a space.
List<({String repo, String key, String mark})> boxes(String body) => [
  for (final (_, found) in _Lines(body).header(_box))
    (
      repo: found.namedGroup('repo')!,
      key: found.namedGroup('key')!,
      mark: found.namedGroup('mark')!.toLowerCase(),
    ),
];

/// The note with more tasks: each box after the last one, each section last.
String addChildren(
  String body,
  List<({String repo, String label, String text})> more,
) {
  if (more.isEmpty) return body;
  final lines = _Lines(body.replaceFirst(RegExp(r'\n+$'), ''));
  final last = lines.header(_box).lastOrNull;
  final at = last == null ? lines.end : last.$1 + 1;
  return [
    ...lines.all.take(at),
    for (final one in more) '- [ ] ${one.repo} (${one.label})',
    ...lines.all.skip(at),
    for (final one in more) ...[
      '## ${one.repo} (${one.label})',
      pythonStrip(one.text),
    ],
  ].join('\n');
}

/// An umbrella where every repo gets [text]: the text once, then the boxes.
String everyRepo(String text, List<String> repos, String label) => [
  'Umbrella: per-repo',
  _every,
  for (final line in pythonStrip(text).split('\n')) stripRight('> $line'),
  for (final repo in repos) '- [ ] $repo ($label)',
].join('\n');

String _shared(_Lines lines) => lines.all
    .take(lines.end)
    .skipWhile((line) => pythonStrip(line) != _every)
    .skip(1)
    .takeWhile((line) => line.startsWith('>'))
    .map((line) => line.substring(line.startsWith('> ') ? 2 : 1))
    .join('\n');

List<(String, String, String)> _parts(_Lines lines, String body) {
  final heads = lines.heads;
  if (heads.isEmpty) {
    final shared = _shared(lines);
    if (shared.isEmpty) return const [];
    return [for (final box in boxes(body)) (box.repo, box.key, shared)];
  }
  final stops = [for (final (at, _) in heads.skip(1)) at, lines.all.length];
  return [
    for (final (n, (at, head)) in heads.indexed)
      (
        head.namedGroup('repo')!,
        head.namedGroup('key')!,
        pythonStrip(lines.all.sublist(at + 1, stops[n]).join('\n')),
      ),
  ];
}

/// The tasks of an umbrella in their order; [umbrella] is the id of the note.
List<Child> children(String body, [String umbrella = '']) {
  final lines = _Lines(body);
  final marks = [
    for (final (_, box) in lines.header(_box))
      (box.namedGroup('key')!, box.namedGroup('mark')!),
  ];
  final seen = <String, int>{};
  final found = <Child>[];
  for (final (n, (repo, key, text)) in _parts(lines, body).indexed) {
    final check = text
        .split('\n')
        .map((line) => _check.matchAsPrefix(pythonStrip(line))?.group(1))
        .nonNulls
        .firstOrNull;
    final occ = seen[key] = (seen[key] ?? -1) + 1;
    final mark = marks.where((m) => m.$1 == key).elementAtOrNull(occ)?.$2;
    found.add(
      Child(
        key: key,
        occ: occ,
        repo: repo,
        index: n,
        text: text,
        title: _title(text, repo),
        scan: scanSize(text),
        doneCheck: (check ?? '').isEmpty ? null : check,
        done: (mark ?? ' ') != ' ',
        cid: '$umbrella-${n + 1}',
        dropped: mark == '-',
      ),
    );
  }
  return found;
}

/// The easiest first: the smallest scan, then the shortest text.
List<Child> ordered(List<Child> kids) {
  (int, int, int) rank(Child c) =>
      c.scan == null ? (1, 0, lengthOf(c.text)) : (0, c.scan!, 0);
  return [...kids]..sort((a, b) {
    final (one, two) = (rank(a), rank(b));
    for (final order in [
      one.$1.compareTo(two.$1),
      one.$2.compareTo(two.$2),
      one.$3.compareTo(two.$3),
    ]) {
      if (order != 0) return order;
    }
    return a.index.compareTo(b.index);
  });
}

/// The note with the open box of task [cid] set to [mark].
String tick(String body, String cid, [String mark = 'x']) {
  final lines = _Lines(body);
  final seen = <String, int>{};
  for (final (i, box) in lines.header(_box).toList()) {
    final key = box.namedGroup('key')!;
    final occ = seen[key] = (seen[key] ?? -1) + 1;
    if (_cid(key, occ) == cid) {
      lines.all[i] = lines.all[i].replaceFirst('[ ]', '[$mark]');
    }
  }
  return lines.all.join('\n');
}

/// The note with [extra] lines at the end of its [index]-th section.
String appendToChild(String body, int index, List<String> extra) {
  final lines = _Lines(body);
  final heads = lines.heads;
  if (index >= heads.length) return body;
  final first = heads[index].$1;
  var end = index + 1 < heads.length ? heads[index + 1].$1 : lines.all.length;
  while (end > first + 1 && pythonStrip(lines.all[end - 1]).isEmpty) {
    end -= 1;
  }
  return [...lines.all.take(end), ...extra, ...lines.all.skip(end)].join('\n');
}
