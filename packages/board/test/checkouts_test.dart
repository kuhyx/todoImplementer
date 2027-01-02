import 'dart:io';

import 'package:board/src/git.dart';
import 'package:board/src/nolimit/checkouts.dart';
import 'package:board/src/nolimit/setup.dart';
import 'package:board/src/nolimit/worktree.dart';
import 'package:test/test.dart';

import 'world.dart';

void main() {
  late World world;
  setUp(() => world = World());
  tearDown(() => world.delete());

  test('the commands are the first bullets outside the fences', () {
    expect(
      commandsOf(
        '```\n- test: `old`\n```\n- Test: ` make test `\n* gate:`x`\n'
        '- test: `second`\n  - dev-server: `y`\n- empty: ` `\n- plain: z\n',
      ),
      {'test': 'make test', 'gate': 'x', 'dev-server': 'y'},
    );
  });

  test('only the clones of kuhy count', () {
    void clone(String name, String url) => world.write(
      '${world.source}/$name/.git/config',
      '[core]\n\tbare = false\n[remote "origin"]\n\turl = $url\n',
    );
    clone('ssh', 'git@github.com:kuhyx/ssh.git');
    clone('https', 'https://token@github.com/Kuhyx/web/');
    clone('other', 'https://github.com/someone/other');
    clone('local', '/srv/kuhyx/local');
    world
      ..write('${world.source}/linked/.git', 'gitdir: x')
      ..write('${world.source}/file', '');
    expect(
      [for (final repo in checkoutsIn(world.source)) (repo.name, repo.slug)],
      [('https', 'kuhyx/web'), ('ssh', 'kuhyx/ssh')],
    );
    expect(checkoutsIn('${world.top}/none'), isEmpty);
  });

  test(
    'each lock asks for its install, one that git ignores does not',
    () async {
      final clone = world.repo(
        commands: {},
        files: {
          for (final file in [
            ...['uv.lock', 'pubspec.lock', 'my app/pubspec.lock', '.x/uv.lock'],
            ...['web/pnpm-lock.yaml', 'web/package-lock.json', 'my app/.fvmrc'],
          ])
            file: '',
          '.gitignore': '/out/',
        },
      );
      world.write('$clone/out/pubspec.lock', '');
      const pub = 'flutter pub get --enforce-lockfile';
      expect(await setupOf(world.env, clone), [
        (
          'setup-pnpm-web',
          'cd web && pnpm install --frozen-lockfile --prefer-offline '
              '--reporter=silent',
        ),
        (
          'setup-npm-web',
          'cd web && npm ci --prefer-offline --no-audit --no-fund '
              '--loglevel=error',
        ),
        ('setup-uv', 'uv sync --frozen --quiet'),
        ('setup-pub', pub),
        ('setup-pub-my app', "cd 'my app' && fvm $pub"),
      ]);
      world.write('$clone/.fvmrc', '');
      expect(
        await setupOf(world.env, clone),
        contains(('setup-pub', 'fvm $pub')),
      );
    },
  );

  test('a worktree starts anew each day, on a branch of that day', () async {
    final clone = world.repo(commands: {'test': 'true'});
    final trees = Worktrees(world.env);
    final repo = Checkout(clone, 'kuhyx/demo');
    await trees.prepare(repo, DateTime(2027, 1, 2, 23, 59));
    final path = world.tree();
    world
      ..write('$path/CLAUDE.md', 'changed')
      ..write('$path/new.txt', '')
      ..change('demo', {'a.txt': 'new'});
    final tree = await trees.prepare(repo, DateTime(2027, 1, 3));
    expect((tree.path, tree.base), (path, 'main'));
    expect(world.git(path, ['status', '--porcelain']), isEmpty);
    expect(File('$path/a.txt').readAsStringSync(), 'new');
    expect(
      world.git(path, ['branch', '--list', 'nolimit/*']),
      ['* nolimit/2027-01-03'].single,
    );
    expect(await trees.commitOf(tree), world.git(clone, ['rev-parse', 'HEAD']));
    Directory(path).deleteSync(recursive: true);
    await trees.prepare(repo, DateTime(2027, 1, 3));
    expect(File('$path/a.txt').existsSync(), isTrue);
  });

  for (final (message, tries) in [
    ('fatal: unable to access: Could not resolve host: github.com', 3),
    ('fatal: Authentication failed', 1),
    ('unable to access: Connection timed out after 60 s', 1),
  ]) {
    test('git fetch has $tries tries after "$message"', () async {
      final log = '${world.top}/log';
      world.script('bin/git', 'echo x >> $log; echo "$message" >&2; exit 128');
      await expectLater(
        Worktrees(world.env).fetch(world.top),
        throwsA(
          isA<GitError>().having((e) => e.message, 'words', endsWith(message)),
        ),
      );
      expect(File(log).readAsLinesSync(), hasLength(tries));
    });
  }

  test('a fetch goes through after one blip', () async {
    final log = '${world.top}/log';
    world.script(
      'bin/git',
      '[[ -e $log ]] && exit 0; touch $log; echo early EOF >&2; exit 128',
    );
    await Worktrees(world.env).fetch(world.top);
  });
}
