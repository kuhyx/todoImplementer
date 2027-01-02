import 'dart:convert';
import 'dart:io';

import 'package:board/src/nolimit/checkouts.dart';
import 'package:board/src/nolimit/cycle.dart';
import 'package:board/src/nolimit/fixers.dart';
import 'package:board/src/nolimit/rebase.dart';
import 'package:board/src/nolimit/steps.dart';
import 'package:board/src/nolimit/tickets.dart';
import 'package:board/src/nolimit/visit.dart';
import 'package:board/src/nolimit/visit_steps.dart';
import 'package:board/src/nolimit/worktree.dart';
import 'package:test/test.dart';

import 'world.dart';

DateTime _now = DateTime(2027, 1, 15, 9);
const String _freshness = 'scripts/check_dependency_freshness.sh';
const String _pins = 'home/.claude/scripts/apply_dep_pins.py';

/// What a package.json script becomes, and the fixers that follow from it.
const Map<String, List<(String, String)>> _scripts = {
  'astro sync && tsc --noEmit && eslint src && astro check': [
    ('fix-eslint', r'pnpm exec eslint --fix --quiet src ; test $? -le 1'),
  ],
  'tsc && pnpm exec eslint --max-warnings 0 web': [
    (
      'fix-eslint',
      r'pnpm exec eslint --fix --quiet --max-warnings 0 web ; test $? -le 1',
    ),
  ],
  'prettier --check src': [
    ('fix-prettier', 'pnpm exec prettier --write --log-level warn src'),
  ],
  'tsc --noEmit': [],
};

void main() {
  late World world;
  setUp(() => world = World());
  tearDown(() => world.delete());

  Future<Outcome> visit({
    bool Function()? mayGoOn,
    bool mayPush = true,
    Duration limit = kStepLimit,
  }) {
    _now = _now.add(const Duration(minutes: 5));
    return Visitor(
      Worktrees(world.env),
      mayGoOn: mayGoOn ?? () => true,
      mayPush: mayPush,
      limit: limit,
    ).visit(checkoutsIn(world.source).single, _now);
  }

  String remote(List<String> words) =>
      world.git('${world.top}/remotes/demo.git', words);
  List<String> log() => remote(['log', '--format=%s', 'main']).split('\n');

  /// A repo whose fixer writes `fixed` and whose gate needs it.
  void fixable(Map<String, String> commands, {String gate = 'cat fixed'}) {
    world
      ..script('bin/ruff', r'[ "$1" = format ] && echo yes >fixed; exit 0')
      ..repo(commands: {'gate': gate, ...commands}, files: {'ruff.toml': ''});
  }

  test('it fixes, tests, pushes and deploys', () async {
    fixable({'deploy': 'cp fixed ${world.top}/live'});
    expect(await visit(), Outcome.deployed);
    expect(log().first, 'Apply lint and format autofixes');
    expect(File('${world.top}/live').readAsStringSync(), 'yes\n');
    expect(world.open, isEmpty);
  });

  test('a repo that names no deploy, or "none", is pushed', () async {
    fixable({'deploy': 'none (a library)'});
    expect(await visit(), Outcome.pushed);
    expect(log(), hasLength(2));
  });

  test('without push the commit stays in the worktree', () async {
    fixable({});
    expect(await visit(mayPush: false), Outcome.green);
    expect(log(), hasLength(1));
  });

  test(
    'a red gate drops the commit and is a ticket until it is green',
    () async {
      fixable({}, gate: 'echo "FAILED tests/a.py::b - no"; exit 1');
      expect(await visit(), Outcome.red);
      expect(log(), hasLength(1));
      expect(world.open.single, startsWith('nolimit-gate-'));
      world.change('demo', {
        'CLAUDE.md': World.claudeMdOf({'gate': 'true'}),
      });
      expect(await visit(), Outcome.pushed);
      expect(world.open, isEmpty);
    },
  );

  test('a cut step ends the visit and is a ticket of its own', () async {
    fixable({}, gate: 'sleep 9');
    expect(await visit(limit: const Duration(seconds: 1)), Outcome.slow);
    final said = jsonDecode(
      File('${world.top}/state/app-errors/slow-steps.json').readAsStringSync(),
    ) as Map<String, Object?>;
    final error = (said['errors']! as List).single as Map<String, Object?>;
    expect(error['signature'], 'slow-nolimit-gate');
    expect(error['kind'], 'perf.slowstep');
    expect(error['message'], contains('(nolimit-gate); make it finish'));
    expect(log(), hasLength(1));
  });

  test('a route that opens ends the visit before the next step', () async {
    fixable({}, gate: 'touch ${world.top}/ran');
    var left = 2;
    expect(await visit(mayGoOn: () => left-- > 0), Outcome.stopped);
    expect(File('${world.top}/ran').existsSync(), isFalse);
    expect(world.open, isEmpty);
  });

  test('a step that something outside stopped is no ticket', () async {
    fixable({}, gate: 'exit 75');
    expect(await visit(), Outcome.stopped);
    expect(world.open, isEmpty);
  });

  test('a repo without a gate gets its lint, and no commit', () async {
    world.repo(commands: {'lint': 'touch new'}, files: {'ruff.toml': ''});
    expect(await visit(), Outcome.readonly);
    expect(File('${world.tree()}/new').existsSync(), isFalse);
  });

  test('each step that a lister prints is a step of the gate', () async {
    world.repo(
      commands: {
        'gate': 'false',
        'gate-steps': 'echo "waiting for build lock" >&2; cat steps',
      },
      files: {'steps': 'echo one >>${world.top}/ran\necho two; exit 3\n'},
    );
    expect(await visit(), Outcome.red);
    expect(File('${world.top}/ran').readAsStringSync(), 'one\n');
    expect(world.tickets.single['detail'], contains('echo two; exit 3'));
    world.change('demo', {'steps': ''});
    expect(await visit(), Outcome.red);
    expect(world.open, contains('nolimit-gate-steps'));
  });

  test('a repo with stamps is tested by the steps of its tool', () async {
    world.repo(
      commands: {'gate': 'false'},
      files: {
        'scripts/check_gate_stamp.sh':
            'echo "\$*" >>${world.top}/ran\n'
            r'[ "$1" = full ] && printf "a note here\nlint\ntest-1\n"; exit 0',
      },
    );
    expect(await visit(), Outcome.green);
    expect(
      File('${world.top}/ran').readAsStringSync(),
      'full --list\nstep lint\nstep test-1\n',
    );
  });

  test('a commit waits for the proof that its hook wants', () async {
    fixable({
      'commit-prep': 'git diff --cached --name-only | sed "s/^/test -f /"',
    });
    expect(await visit(), Outcome.pushed);
    world.change('demo', {
      'fixed': 'old\n',
      'CLAUDE.md': World.claudeMdOf({
        'gate': 'true',
        'commit-prep': 'echo false',
      }),
    });
    expect(await visit(), Outcome.red);
    expect(world.open, ['nolimit-commit-prep']);
    expect(log().first, 'change');
  });

  test(
    'files that no test covers are tickets, the report is no commit',
    () async {
      world.script('bin/coverage-gaps', r'''
[ "$*" = "lcov.info --json --max-files 10" ] && [ -f lcov.info ] || exit 2
echo '{"files": [{"path": "lib/a.dart", "missed_lines": "3-5", "missed_branch_count": 2}, {"path": 4}]}'
exit 1''');
      fixable({
        'coverage': 'touch lcov.info; exit 1',
        'coverage-gaps': 'coverage-gaps lcov.info',
      });
      expect(await visit(), Outcome.pushed);
      expect(
        world.tickets.single['message'],
        'the no-limit runner found lib/a.dart not fully covered '
        '(lines 3-5, 2 branches): cover it',
      );
      expect(
        remote(['ls-tree', '--name-only', 'main']),
        isNot(contains('lcov')),
      );
      world.change('demo', {
        'CLAUDE.md': World.claudeMdOf({
          'gate': 'true',
          'coverage': 'exit 7',
          'coverage-gaps': 'coverage-gaps lcov.info',
        }),
      });
      expect(await visit(), Outcome.green);
      expect(world.open, ['nolimit-coverage']);
    },
  );

  group('a repo with versions to bump', () {
    void bumpable({required String gate, String pins = 'echo 2 >pins'}) {
      world
        ..write(
          '${world.top}/$_pins',
          'import os, sys\nsys.exit(os.system("""$pins""") >> 8)\n',
        )
        ..repo(
          commands: {'gate': gate},
          files: {_freshness: '', 'pins': '1\n'},
        );
    }

    test('gets them in one commit, and its gate runs once', () async {
      bumpable(gate: 'echo ran >>${world.top}/ran; grep 2 pins');
      expect(await visit(), Outcome.pushed);
      expect(log().first, 'Bump dependency pins to the newest stable');
      expect(File('${world.top}/ran').readAsStringSync(), 'ran\n');
    });

    test('keeps the old ones when only they are green', () async {
      bumpable(gate: 'grep 1 pins');
      expect(await visit(), Outcome.green);
      expect(world.open, ['nolimit-bump']);
      expect(log(), hasLength(1));
    });

    test('has one ticket when its gate is red without them too', () async {
      bumpable(gate: 'false');
      expect(await visit(), Outcome.red);
      expect(world.open, ['nolimit-gate']);
    });

    test('goes on without them when the tool fails', () async {
      bumpable(gate: 'grep 1 pins', pins: 'echo 2 >pins; exit 3');
      expect(await visit(), Outcome.green);
      expect(world.open, ['nolimit-bump']);
      expect(log(), hasLength(1));
    });
  });

  for (final MapEntry(key: script, value: wanted) in _scripts.entries) {
    test('the fixers that follow from "$script"', () {
      final tree = world.top;
      final package = jsonEncode({
        'scripts': {'bad': 3, 'x': script},
      });
      world.write('$tree/package.json', package);
      expect(fixersOf(tree), isEmpty, reason: 'it has no lock of pnpm');
      world.write('$tree/pnpm-lock.yaml', '');
      expect(fixersOf(tree), wanted);
    });
  }

  test('the cycle visits each repo once and starts again', () {
    final cycle = Cycle(world.env);
    const repos = [Checkout('/a', 'kuhyx/a'), Checkout('/b', 'kuhyx/b')];
    world.write('${world.root}/nolimit.json', '{"active": true}');
    final seen = <String>[];
    for (var i = 0; i < 3; i++) {
      final repo = cycle.next(repos)!;
      seen.add(repo.name);
      cycle.finish(repo.name, .green, _now);
    }
    expect(seen, ['a', 'b', 'a']);
    expect(cycle.next(const []), isNull);
    cycle.finishChore('rebase', {'cards': <String, String>{}}, _now);
    final data = jsonDecode(
      File('${world.root}/nolimit.json').readAsStringSync(),
    );
    expect(data, containsPair('active', true));
    expect(data, containsPair('cycle', ['a']));
    expect(
      data,
      containsPair('last', {
        'repo': 'a',
        'result': 'green',
        'at': _now.millisecondsSinceEpoch / 1000,
      }),
    );
  });

  test('cards that wait come to the newest commit', () async {
    final clone = world.repo(commands: {}, files: {'a': '1\n'});
    for (final (card, stage) in [
      ('clean', 'term'),
      ('clash', 'term'),
      ('dirty', 'term'),
      ('over', 'shipped'),
    ]) {
      final tree = '${world.root}/$card/wt';
      world
        ..git(clone, ['worktree', 'add', '-q', '-b', 'todo/$card', tree])
        ..write(
          '${world.root}/$card/state.json',
          jsonEncode({
            'stage': stage,
            'updated': 1,
            'worktree': tree,
            'repo': 'kuhyx/demo',
          }),
        );
    }
    world
      ..write('${world.root}/dirty/wt/a', '2\n')
      ..write('${world.root}/clash/wt/a', '3\n')
      ..git('${world.root}/clash/wt', ['commit', '-qam', 'mine'])
      ..change('demo', {'a': '4\n'});
    final trees = Worktrees(world.env);
    final chore = Rebase(StepRunner(world.env), Tickets(trees));
    Future<Object?> run() async =>
        (await chore.run(world.root, _now, mayGoOn: () => true))['cards'];
    expect(await run(), {
      'clash': 'conflict: ticket filed',
      'clean': 'rebased',
      'dirty': 'skipped: changes',
    });
    expect(File('${world.root}/clean/wt/a').readAsStringSync(), '4\n');
    expect(File('${world.root}/clash/wt/a').readAsStringSync(), '3\n');
    expect(world.open, ['nolimit-rebase']);
    expect(await run(), containsPair('clean', 'current'));
  });
}
