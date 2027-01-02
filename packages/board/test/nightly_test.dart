import 'dart:io';

import 'package:board/src/files.dart';
import 'package:test/test.dart';

import 'world.dart';

const String _capped =
    "echo 'TIME CAP: this capped.sh job was killed at 60s. Rule: ...'; "
    'exit 143';
const String _contract = 'scripts/check_repo_contract.sh';
const Duration _slow = Duration(minutes: 2);

void main() {
  late World world;
  setUp(() => world = World());
  tearDown(() => world.delete());

  test('the bullet `nightly` goes before `gate` and `test`', () async {
    world.repo(commands: {'test': 'false', 'gate': 'false', 'nightly': 'true'});
    expect(await world.night(), {'demo': 'green'});
    expect(world.open, isEmpty);
    expect(world.said, ['night run demo: green']);
  });

  test('a red repo has a ticket until it is green', () async {
    world.repo(
      commands: {'test': "echo 'FAILED tests/test_a.py::test_b'; exit 1"},
    );
    expect(await world.night(), {'demo': 'red'});
    expect(await world.night(days: .5), {'demo': 'red'});
    final ticket = world.tickets.single;
    expect(ticket['signature'], startsWith('nolimit-nightly-'));
    expect(ticket['count'], 2);
    expect(ticket['message'], contains('found tests/test_a.py::test_b red'));
    expect(ticket['app'], 'demo');
    expect(ticket['repo'], 'kuhyx/demo');
    world.change('demo', {
      'CLAUDE.md': World.claudeMdOf({'test': 'true'}),
    });
    expect(await world.night(days: 1), {'demo': 'green'});
    expect(world.open, isEmpty);
  }, timeout: const Timeout(_slow));

  test(
    'the ticket names the test that failed before many green ones',
    () async {
      world.repo(
        commands: {
          'test':
              "echo 'ERROR tests/test_a.py::test_b - Failed: why'; "
              "seq -f '+%g: green' 1 500; exit 2",
        },
      );
      expect(await world.night(), {'demo': 'red'});
      final ticket = world.tickets.single;
      expect(ticket['message'], contains('tests/test_a.py::test_b'));
      expect(
        ticket['detail'],
        allOf(
          contains('ERROR tests/test_a.py::test_b - Failed: why\n...\n'),
          endsWith('+500: green'),
        ),
      );
    },
  );

  test('a step that a session cut says nothing about the repo', () async {
    world.repo(commands: {'test': 'true'});
    expect(await world.night(), {'demo': 'green'});
    final file = '${world.root}/nolimit-nightly.json';
    final before = File(file).readAsStringSync();
    world.change('demo', {
      'CLAUDE.md': World.claudeMdOf({'test': _capped}),
    });
    expect(await world.night(days: .1), {'demo': 'cut'});
    expect(world.open, isEmpty);
    expect(File(file).readAsStringSync(), before);
    expect(world.said, contains(contains("stopped at the session's time cap")));
    world.change('demo', {
      'CLAUDE.md': World.claudeMdOf({'test': 'exit 75'}),
    });
    expect(await world.night(days: .2), {'demo': 'cut'});
    expect(
      world.said,
      contains(contains('was stopped from outside (exit 75)')),
    );
  }, timeout: const Timeout(_slow));

  test('a cut step closes no ticket and hides no red step', () async {
    world.repo(commands: {'test': _capped}, files: {_contract: 'exit 1\n'});
    expect(await world.night(), {'demo': 'red'});
    expect(world.open, ['nolimit-contract']);
    world.change('demo', {_contract: '#\n'});
    expect(await world.night(days: .1), {'demo': 'cut'});
    expect(world.open, ['nolimit-contract']);
  }, timeout: const Timeout(_slow));

  test('a suite that is too long for the night is a ticket', () async {
    world.repo(commands: {'test': 'sleep 30'});
    expect(await world.night(limit: const Duration(seconds: 1)), {
      'demo': 'red',
    });
    expect(world.open, ['nolimit-nightly']);
    expect(world.tickets.single['detail'], startsWith('exit None after '));
  });

  test('a green commit rests for a week unless it is named', () async {
    world.repo(commands: {'test': 'true'});
    expect(await world.night(), {'demo': 'green'});
    expect(await world.night(days: 1), isEmpty);
    expect(await world.night(names: ['demo'], days: 1), {'demo': 'green'});
    expect(await world.night(days: 9), {'demo': 'green'});
  }, timeout: const Timeout(_slow));

  test('what the tests write goes away, the installs stay', () async {
    final clone = world.repo(
      commands: {
        'test':
            'echo x > new.txt; echo y >> CLAUDE.md; '
            'mkdir -p build node_modules .venv && '
            'touch build/a node_modules/b .venv/pyvenv.cfg',
      },
      files: {'.gitignore': 'build/\nnode_modules/\n.venv/\n'},
    );
    final remote = world.git(clone, ['ls-remote', 'origin']);
    final tree = world.tree();
    expect(await world.night(), {'demo': 'green'});
    expect(File('$tree/new.txt').existsSync(), isFalse);
    expect(Directory('$tree/build').existsSync(), isFalse);
    Directory('$tree/build').createSync();
    expect(await world.night(days: .1), isEmpty);
    expect(Directory('$tree/build').existsSync(), isFalse);
    expect(File('$tree/node_modules/b').existsSync(), isTrue);
    expect(File('$tree/.venv/pyvenv.cfg').existsSync(), isTrue);
    expect(world.git(tree, ['status', '--porcelain']), isEmpty);
    expect(world.git(clone, ['ls-remote', 'origin']), remote);
    expect(world.git(clone, ['status', '--porcelain']), isEmpty);
  }, timeout: const Timeout(_slow));

  test('a website also gets the strict check for agents', () async {
    world.repo(
      commands: {'test': 'true'},
      files: {
        'scripts/check_agent_ready.sh':
            r'[[ "$*" == "--strict --install" ]] && exit 1',
      },
    );
    expect(await world.night(), {'demo': 'red'});
    expect(world.open, ['nolimit-agent-ready']);
  });

  test('the look check is for a repo without the contract', () async {
    world
      ..write(
        '${world.source}/utils/repo_contract/component_styles.py',
        "raise SystemExit('1 look of its own')",
      )
      ..repo(commands: {'test': 'true'}, name: 'alpha')
      ..repo(
        commands: {'test': 'true'},
        name: 'beta',
        files: {_contract: '#\n'},
      );
    expect(await world.night(), {'alpha': 'red', 'beta': 'green'});
    expect(world.open, ['nolimit-looks']);
  });

  test('the oldest test is first, and the budget ends the night', () async {
    world
      ..repo(commands: {'test': 'true'}, name: 'alpha')
      ..repo(commands: {'test': 'true'}, name: 'beta');
    expect(await world.night(names: ['alpha']), {'alpha': 'green'});
    final start = DateTime(2027, 1, 16);
    final late = start.add(const Duration(hours: 7));
    final times = [start, start, late].iterator;
    DateTime next() => (times..moveNext()).current;
    expect(await world.night(clock: next, sideBySide: 1), {'beta': 'green'});
    expect(
      world.said.last,
      'night run alpha: out of time, it is first tomorrow',
    );
  }, timeout: const Timeout(_slow));

  test('two repos are tested at once, and none is lost', () async {
    // Each waits for the file of the other one. An install needs no place.
    world.script('bin/uv', r'''
touch "$HOME/${PWD##*/}"
for ((i = 0; i < 200; i++)); do
	[[ -e "$HOME/alpha" && -e "$HOME/beta" ]] && exit 1
	sleep 0.1
done''');
    for (final name in ['alpha', 'beta']) {
      world.repo(commands: {}, name: name, files: {'uv.lock': ''});
    }
    expect(await world.night(), {'alpha': 'red', 'beta': 'red'});
    expect(world.open, ['nolimit-setup-uv', 'nolimit-setup-uv']);
    expect(
      readJson('${world.root}/nolimit-nightly.json'),
      allOf(contains('alpha'), contains('beta')),
    );
  });

  test('a repo that git cannot fetch is red, the others go on', () async {
    world
      ..repo(commands: {'test': 'true'}, name: 'alpha')
      ..repo(commands: {'test': 'true'}, name: 'beta');
    Directory('${world.top}/remotes/alpha.git').deleteSync(recursive: true);
    // A folder in the place of the lock: no GitError.
    Directory('${world.root}/nolimit/.lock.beta').createSync(recursive: true);
    world.repo(commands: {'test': 'true'}, name: 'gamma');
    expect(await world.night(), {'alpha': 'red', 'gamma': 'green'});
    expect(world.open, ['nolimit-git']);
    expect(world.said, contains(startsWith('night run beta failed: ')));
    expect(readJson('${world.root}/nolimit-nightly.json'), {
      'alpha': containsPair('sha', ''),
      'gamma': containsPair('result', 'green'),
    });
  });
}
