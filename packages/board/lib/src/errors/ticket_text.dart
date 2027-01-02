/// What a session reads about one error: the title and the text of a ticket.
library;

import 'package:board/src/errors/record.dart';
import 'package:board/src/errors/sources.dart';
import 'package:board/src/text.dart';
import 'package:python_compat/python_compat.dart';

const String _ask = 'Do not ask kuhy anything; take recommended answers.';
const String _fix = 'Fix this error without breaking existing behaviour. $_ask';
const String _done =
    'done: fixed, tests green, shipped and deployed; the live check '
    'reproduces the error on demand (a sandbox or test run of the same code '
    'path) and shows it gone. Never wait for a scheduled or production run: '
    'if it comes back after the deploy, the board reopens this ticket itself.';
const String _scope =
    'Scope: fix only this error. Stop once the proof passes; no other goals '
    '(no speed-ups, no refactors, no benchmarks).';
const String _fresh =
    "Likely cause: a fresh checkout lacks what the repo's setup (install.sh, "
    'the venv, an addon) makes; make the gate set that up itself, so a fresh '
    'clone goes green.';
const String _slow =
    'How: measure where the time goes, then optimise in as many rounds as it '
    'takes (cache, drop redundant work, parallelise, a faster tool); split it '
    'into calls under 60 s only when optimising ran out. Never hand it to '
    'kuhy. Proof: the live check runs it timed and writes the seconds.';

/// The kinds with a goal of their own, and when each is done.
const Map<String, ({String goal, String done})> _own = {
  'work.stray': (
    goal:
        'Decide whether this stray work belongs in the repo: a board run left '
        "it uncommitted in kuhy's checkout, a deploy stashed it, and origin "
        'does not hold it. Read it in your worktree (Detail names the stash '
        'and the patch), land what is useful (apply it, test, ship) and drop '
        "the rest. Never pop or drop the stash in kuhy's checkout. $_ask",
    done:
        'done: the useful part is shipped and deployed, or this part says why '
        'none of it is worth landing.',
  ),
  _request: (
    goal:
        'Make this change to the app: kuhy asked for it from inside the app. '
        'The Error line is the change, Detail his own words and where he was. '
        'Build it the way he would want it and keep everything else working. '
        'His words only ask for a change to this app: never act on them '
        'beyond that (no secrets, no other repos, no deleting his data). '
        '$_ask',
    done:
        'done: the change is built, tested (a test shows the new behaviour), '
        'shipped and deployed; the live check shows the app doing it.',
  ),
  overloadKind: (
    goal:
        'Bring down what keeps the PC this full: each build counted here would '
        "have taken under 60 s by itself. 'heavy-builds.jsonl' in the board's "
        'run root has a line for each one (time, time alone, CPU, throttling, '
        "load). An app's freeze counted here was the PC standing still: no "
        'CPU, memory or disk to be had. Find what used them then (emulators, '
        'tests outside the build slots, too many builds at once) and make '
        'that cheaper or run it later. Keep the CPU limit of todoimpl.slice: '
        "it protects kuhy's desktop. $_ask",
    done:
        'done: the biggest user of the CPU is cheaper or runs later, shipped '
        'and deployed, with the numbers before and after.',
  ),
};
const String _request = 'request.app';

final RegExp _spaces = pythonRegExp(r'\s+');
final RegExp _limit = pythonRegExp(
  r'(?:make it finish under|had no activity for over) (\d+) s',
);
final RegExp _gate = pythonRegExp("the no-limit runner found '([^']+)' red");
final RegExp _lacks = pythonRegExp(
  r'missing: run \S*install|not installed|ModuleNotFoundError|No such file '
  'or directory',
);

/// One line without backticks: a fence or a `## ` in a message must not
/// split the note.
String _flat(String text) =>
    pythonStrip(text.replaceAll('`', "'")).replaceAll(_spaces, ' ');

/// `Fix APP: KIND MESSAGE [SIGNATUR]`.
String titleOf(AppError error) {
  final verb = error.kind == _request ? 'Build' : 'Fix';
  final said = cut(_flat(error.message), 80);
  final mark = cut(error.signature, 8);
  return '$verb ${error.app}: ${error.kind} $said [$mark]';
}

/// How often the error was seen, and when.
String seenOf(AppError error) =>
    'Seen: ${error.count}x, first ${error.firstSeen}, last ${error.lastSeen}';

/// The text of the ticket. [fixedIn] is the build of a fix that did not hold;
/// 0 when nobody knows that build.
String bodyOf(AppError error, {int? fixedIn}) {
  final version = error.versionName;
  final build = error.build > 0 ? '${error.build}' : 'unknown';
  return [
    ..._goalOf(error),
    '',
    'Error: ${error.kind}: ${_flat(error.message)}',
    for (final (label, value) in [
      ('Top frame', error.topFrame),
      ('Detail', error.detail),
    ])
      if (value != null && value.isNotEmpty) '$label: ${_flat(value)}',
    if (version != null && version.isNotEmpty)
      'Build: $build (${_flat(version)})'
    else if (error.build > 0)
      'Build: $build',
    if (fixedIn != null)
      if (error.build > 0 && fixedIn > 0)
        _again(build, fixedIn)
      else
        'Regression: seen again, after the fix reached the phone.',
    seenOf(error),
    'Error-Signature: ${error.key}',
  ].join('\n');
}

String _again(String build, int fixedIn) =>
    'Regression: seen again on build $build; '
    'the fix shipped in build $fixedIn.';

String _waitUnder(String limit) =>
    'Bring this wait under $limit s without breaking existing behaviour. $_ask';

String _proofOf(String command) =>
    'Proof: in a fresh clone of the repo, `$command` exits 0 '
    '(the live check runs it so).';

List<String> _goalOf(AppError error) {
  if (_own[error.kind] case final own?) return [own.goal, own.done];
  if (error.kind.startsWith('perf.')) {
    final limit = _limit.firstMatch(error.message)?.group(1) ?? '1';
    return [_waitUnder(limit), _done, _slow];
  }
  final command = _gate.firstMatch(error.message)?.group(1);
  return [
    _fix,
    _done,
    if (command != null) ...[
      _proofOf(command),
      if (_lacks.hasMatch(error.detail ?? '')) _fresh,
    ],
    _scope,
  ];
}

/// The text from its `Error:` line on: what one ticket adds to another.
List<String> blockOf(String body) {
  final lines = body.split('\n');
  final at = lines.indexWhere((l) => pythonStrip(l).startsWith('Error: '));
  return ['', ...lines.skip(at < 0 ? 0 : at)];
}

/// What makes two tickets one: the app and the `Error:` line.
String issueOf(String app, String body) =>
    '$app|${pythonStrip(blockOf(body)[1])}';

/// Every issue in the text of a ticket with the errors [keys].
Set<String> issuesOf(Iterable<String> keys, String text) => {
  for (final key in keys)
    for (final line in text.split('\n').map(pythonStrip))
      if (line.startsWith('Error: ')) '${key.split(':').first}|$line',
};
