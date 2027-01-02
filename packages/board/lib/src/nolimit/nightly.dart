/// The full tests of each repo on this computer, every night. Python:
/// `nolimit/nightly.py` says why it does each thing as it does.
library;

import 'dart:async';
import 'dart:collection';

import 'package:board/src/files.dart';
import 'package:board/src/git.dart';
import 'package:board/src/nolimit/checkouts.dart';
import 'package:board/src/nolimit/setup.dart';
import 'package:board/src/nolimit/steps.dart';
import 'package:board/src/nolimit/tickets.dart';
import 'package:board/src/nolimit/worktree.dart';
import 'package:board/src/places.dart';
import 'package:board/src/runs/scratch.dart';
import 'package:board/src/shell_words.dart';
import 'package:python_compat/python_compat.dart';

const Duration _limit = Duration(minutes: 45);
const Duration _budget = Duration(hours: 6);
const Duration _fresh = Duration(days: 7);
const int _sideBySide = 8;
const String _contract = 'scripts/check_repo_contract.sh';
const String _agentReady = 'scripts/check_agent_ready.sh';
const String _looks = 'utils/repo_contract/component_styles.py';

/// What a night says of a repo.
enum Result {
  /// Each step passed.
  green,

  /// A step failed and has a ticket.
  red,

  /// Something outside ended a step: the last result of the repo stays.
  cut,
}

double _at(Object? seen) => switch (seen) {
  {'at': final num at} => at.toDouble(),
  _ => 0,
};

/// One run over the repos.
class Night {
  /// With the environment [env]. [say] gets each line of the log.
  new(
    this.env, {
    required this.say,
    this.clock = DateTime.now,
    this.limit = _limit,
    this.sideBySide = _sideBySide,
    StepRunner? steps,
  }) : _trees = Worktrees(env),
       _steps = steps ?? StepRunner(env);

  /// The environment.
  final Map<String, String> env;

  /// Takes a line of the log.
  final void Function(String line) say;

  /// Gives the time of now.
  final DateTime Function() clock;

  /// How long one command may take, without its wait for a place.
  final Duration limit;

  /// How many repos it visits at once.
  final int sideBySide;

  final Worktrees _trees;
  final StepRunner _steps;

  Tickets get _tickets => Tickets(_trees);

  String get _file => '${runRoot(env)}/nolimit-nightly.json';

  Map<String, Object?> _load() => switch (readJson(_file)) {
    final Map<String, Object?> seen => seen,
    _ => {},
  };

  /// The steps of the commit in [tree], as names and commands.
  List<(String, String)> commandsIn(String tree) {
    final said = commandsOf(claudeMd(tree));
    final full = said['nightly'] ?? said['gate'] ?? said['test'];
    final looks = '${sourceRoot(env)}/$_looks';
    return [
      if (full != null) ('nightly', full),
      if (isFile('$tree/$_contract'))
        ('contract', 'bash $_contract')
      else if (isFile(looks))
        ('looks', 'python3 ${shellQuote(looks)}'),
      if (isFile('$tree/$_agentReady'))
        ('agent-ready', 'bash $_agentReady --strict --install'),
    ];
  }

  /// Makes a ticket of a step that did not pass, unless something outside
  /// ended it.
  Future<Result> _missed(Checkout repo, Step done, DateTime now) async {
    final head = 'night run ${repo.name}: ${done.name}';
    if (done.isCapped) {
      say(
        "$head stopped at the session's time cap after "
        '${pythonGeneral(done.seconds)} s, not tested: ${done.command}',
      );
      return .cut;
    }
    if (done.isStopped) {
      say(
        '$head was stopped from outside (exit ${done.code}), not tested: '
        '${done.command}',
      );
      return .cut;
    }
    await _tickets.red(repo, done, now);
    return .red;
  }

  /// Runs each step of [repo] in [tree], also after a red one.
  Future<Result> _visit(Checkout repo, String tree, DateTime now) async {
    for (final (name, command) in await setupOf(env, tree)) {
      final done = await _steps.run(name, command, tree, limit);
      if (!done.isPassed) return await _missed(repo, done, now);
    }
    final missed = <Result>{};
    for (final (name, command) in commandsIn(tree)) {
      final done = await _steps.run(name, command, tree, limit);
      if (!done.isPassed) missed.add(await _missed(repo, done, now));
    }
    if (missed.isNotEmpty) return missed.contains(Result.red) ? .red : .cut;
    await _tickets.resolve(repo, now);
    return .green;
  }

  /// Whether [last] says that the commit [sha] was green a short time ago.
  bool _isFresh(Object? last, String sha, DateTime now) => switch (last) {
    {'sha': final String tested, 'result': 'green'} =>
      tested == sha && secondsOf(now) - _at(last) < _fresh.inSeconds,
    _ => false,
  };

  /// Tests [repo] and writes what it gave; null when its commit is fresh.
  Future<Result?> _one(
    Checkout repo,
    DateTime now, {
    required bool isNamed,
  }) async {
    final last = _load()[repo.name];
    final scratch = Scratch(env, apply: true);
    final found = await _trees.exclusive<(String, Result?)>(() async {
      try {
        final tree = await _trees.prepare(repo, now);
        final sha = await _trees.commitOf(tree);
        if (!isNamed && _isFresh(last, sha, now)) {
          // What a tick of the day built.
          await scratch.dropOutput(tree.path);
          return (sha, null);
        }
        final result = await _visit(repo, tree.path, now);
        await _trees.discard(tree);
        await scratch.dropOutput(tree.path);
        return (sha, result);
      } on GitError catch (error) {
        final step = Step('git', 'git fetch/worktree', 1, tail: error.message);
        await _tickets.red(repo, step, now);
        return ('', Result.red);
      }
    }, repo.name);
    final (sha, result) = found;
    if (result == null || result == .cut) return result;
    await _trees.exclusive(() async {
      writeJson(_file, {
        ..._load(),
        repo.name: {'sha': sha, 'result': result.name, 'at': secondsOf(now)},
      });
    });
    return result;
  }

  /// Tests the repos [names], or each one that is due; gives what each gave.
  ///
  /// The repo with the oldest test is first, and no visit starts when the
  /// night is over: the next night goes on there.
  Future<Map<String, Result>> run([List<String> names = const []]) async {
    final began = clock();
    final seen = _load();
    double at(Checkout repo) => _at(seen[repo.name]);
    final due = Queue.of(
      [
        for (final repo in checkoutsIn(sourceRoot(env)))
          if (names.isEmpty || names.contains(repo.name)) repo,
      ]..sort((a, b) {
        final first = at(a).compareTo(at(b));
        return first != 0 ? first : compareByCodePoint(a.name, b.name);
      }),
    );
    final results = <String, Result>{};
    Future<void> visitor() async {
      while (due.isNotEmpty) {
        final repo = due.removeFirst();
        final now = clock();
        if (now.difference(began) > _budget) {
          say('night run ${repo.name}: out of time, it is first tomorrow');
          continue;
        }
        try {
          final result = await _one(repo, now, isNamed: names.isNotEmpty);
          if (result == null) continue;
          results[repo.name] = result;
          say('night run ${repo.name}: ${result.name}');
          // One broken repo must not end the night.
          // ignore: avoid_catches_without_on_clauses
        } catch (error, trace) {
          say('night run ${repo.name} failed: $error\n$trace');
        }
      }
    }

    await Future.wait([for (var i = 0; i < sideBySide; i++) visitor()]);
    return results;
  }
}
