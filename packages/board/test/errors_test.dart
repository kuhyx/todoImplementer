import 'dart:io';

import 'package:board/src/errors/archived.dart';
import 'package:board/src/errors/auto_note.dart';
import 'package:board/src/errors/ledger.dart';
import 'package:board/src/errors/sources.dart';
import 'package:board/src/errors/tracker.dart';
import 'package:board/src/files.dart';
import 'package:board/src/notes/client.dart';
import 'package:board/src/notes/task.dart';
import 'package:board/src/notes/umbrella.dart';
import 'package:test/test.dart';

import 'fake_app.dart';
import 'world.dart';

const String _id = 'aaaa1111';

Map<String, Object?> _error(
  String signature, {
  String app = 'demo',
  String repo = 'kuhyx/demo',
  String kind = 'crash',
  String? message,
  int count = 1,
  int build = 0,
  String last = '2027-01-02T10:00:00Z',
  bool isOpen = true,
}) => {
  'app': app,
  'repo': repo,
  'signature': signature,
  'kind': kind,
  'message': message ?? 'it broke at $signature',
  'count': count,
  'first_seen': '2027-01-01T10:00:00Z',
  'last_seen': last,
  'build': build,
  'open': isOpen,
};

void main() {
  late World world;
  late FakeApp app;
  late TodoClient client;
  late List<String> warned;
  var now = 1e9;

  void report(List<Object?> errors, {String name = 'demo'}) => writeJson(
    '${world.top}/state/app-errors/$name.json',
    {'version': 1, 'errors': errors},
  );

  Future<String> add(String text) async {
    app.notes[_id] = text;
    return '$_id-2222-3333';
  }

  Future<Map<String, int>> tick({AddNote? adder}) => Tracker(
    world.root,
    sources: Sources(world.env, warn: warned.add),
    note: AutoNote(world.root, client, add: adder ?? add),
    archived: ArchivedRepos(world.root, world.env, now: now),
    now: now,
    warn: warned.add,
  ).run();

  List<Child> tickets() => children(app.notes[_id] ?? '');
  Entry? entry(String key) => loadErrors(world.root)[key];
  String textOf(String key) =>
      File('${world.root}/auto-tickets/${labelOf([key])}.md')
          .readAsStringSync();

  setUp(() async {
    world = World();
    app = await FakeApp.start();
    client = TodoClient(app.url, 'token');
    warned = [];
    now = 1e9;
    world
      ..script('bin/gh', r'echo "[]"; [ "$1" = repo ] || echo false')
      ..script('bin/app-errors', 'echo "\$*" >> ${world.top}/told');
  });
  tearDown(() async {
    await app.stop();
    world.delete();
  });

  test('an open error gets one ticket, and a second look changes '
      'nothing', () async {
    report([_error('one'), _error('two', isOpen: false)]);
    expect(await tick(), {'filed': 1});
    expect(tickets().single.repo, 'kuhyx/demo');
    expect(tickets().single.title, 'Fix demo: crash it broke at one [one]');
    expect(tickets().single.text, contains('Error-Signature: demo:one'));
    expect(textOf('demo:one'), contains('\nError: crash: it broke at one\n'));
    expect(entry('demo:one'), {
      'state': 'ticket',
      'repo': 'kuhyx/demo',
      'title': 'Fix demo: crash it broke at one [one]',
      'count': 1,
      'starts': 0,
      'missing': 0,
    });
    expect(await tick(), isEmpty);
    expect(app.changed, isEmpty);
    expect(warned, isEmpty);
  });

  test('a new count goes in the text and not in the note', () async {
    report([_error('one')]);
    await tick();
    final note = app.notes[_id];
    report([_error('one', count: 9)]);
    expect(await tick(), isEmpty);
    expect(textOf('demo:one'), contains('\nSeen: 9x, first 2027-01-01'));
    expect('Seen:'.allMatches(textOf('demo:one')), hasLength(1));
    expect(app.notes[_id], note);
    expect(entry('demo:one')!['count'], 9);
  });

  test('the same error under more names is one ticket', () async {
    const message = 'slow start';
    report([_error('a', message: message), _error('b', message: message)]);
    expect(await tick(), {'filed': 2});
    report([
      for (final name in ['a', 'b', 'c']) _error(name, message: message),
      _error('d', message: message, app: 'other'),
    ]);
    expect(await tick(), {'joined': 1, 'filed': 1});
    expect(
      [for (final one in tickets()) one.text.split('\n').skip(2).toList()],
      [
        [for (final name in 'abc'.split('')) 'Error-Signature: demo:$name'],
        ['Error-Signature: other:d'],
      ],
    );
    report([_error('b', message: message, count: 5)]);
    await tick();
    final seen = textOf('demo:a').split('\n').where((l) => l.startsWith('See'));
    expect(
      [for (final line in seen) line.split(',').first],
      ['Seen: 1x', 'Seen: 5x', 'Seen: 1x'],
    );
  });

  test('a shipped fix is told to its source, and holds until the error comes '
      'back', () async {
    void fixed() => putError(world.root, 'demo:one', {
      'state': 'shipped',
      'repo': 'kuhyx/demo',
      'commit': 'abc',
      'shipped_at': DateTime.utc(2027, 1, 2, 12).millisecondsSinceEpoch / 1000,
    });
    report([_error('one')]);
    fixed();
    world.script('bin/app-errors', 'exit 1');
    expect(await tick(), isEmpty);
    expect(entry('demo:one')!['state'], 'shipped');
    expect(warned.single, contains('trying again'));
    world.script('bin/app-errors', 'echo "\$*" >> ${world.top}/told');
    expect(await tick(), {'settled': 1});
    expect(File('${world.top}/told').readAsStringSync(), contains('demo one'));
    expect(tickets(), isEmpty, reason: 'it was last seen before the fix');
    report([_error('one', last: '2027-01-02T12:00:01Z')]);
    expect(await tick(), {'reopened': 1, 'filed': 1});
    expect(textOf('demo:one'), contains('after the fix reached the phone'));
  });

  test('with builds on both sides the build decides', () async {
    putError(world.root, 'demo:one', {'state': 'fixed', 'fixed_build': 7});
    report([_error('one', build: 6)]);
    expect(await tick(), isEmpty);
    report([_error('one', build: 7)]);
    expect(await tick(), {'reopened': 1, 'filed': 1});
    expect(textOf('demo:one'), contains('shipped in build 7.'));
  });

  test('a ticket that is away twice comes back; without an answer it is not '
      'away', () async {
    report([_error('one')]);
    await tick();
    app.notes[_id] = app.notes[_id]!.replaceFirst('- [ ]', '- [-]');
    expect(await tick(), isEmpty);
    expect(entry('demo:one')!['missing'], 1);
    final good = client;
    client = TodoClient('http://127.0.0.1:1/mcp', 'token');
    expect(await tick(), isEmpty);
    expect(entry('demo:one')!['missing'], 1);
    client = good;
    expect(await tick(), {'filed': 1});
    expect([for (final one in tickets()) one.dropped], [true, false]);
    expect(await tick(), isEmpty);
  });

  test('a ticked ticket holds its error until the note closes', () async {
    report([_error('one')]);
    await tick();
    app.notes[_id] = app.notes[_id]!.replaceFirst('- [ ]', '- [x]');
    for (var i = 0; i < 3; i++) {
      expect(await tick(), isEmpty);
    }
    app.closed.add(_id);
    await tick();
    expect(
      await tick(
        adder: (text) async {
          app.notes['bbbb2222'] = text;
          return 'bbbb2222';
        },
      ),
      {'filed': 1},
    );
  });

  test('a full note takes what fits; the rest waits', () async {
    final many = [for (var i = 100; i < 260; i++) _error('number-$i')];
    report(many);
    final first = (await tick())['filed']!;
    expect(first, inExclusiveRange(20, 160));
    expect(File('${world.root}/auto-tickets').parent.existsSync(), isTrue);
    expect(app.notes[_id]!.length, lessThanOrEqualTo(15 * 1024));
    expect(await tick(), isEmpty);
    expect(loadErrors(world.root), hasLength(first));
  });

  test('a repo that is archived or gone has no tickets', () async {
    report([_error('one'), _error('two', repo: 'kuhyx/other')]);
    await tick();
    world.script('bin/gh', '''
echo "\$*" >> ${world.top}/asked
[ "\$1" = repo ] || { echo "gh: Not Found (HTTP 404)" >&2; exit 1; }
echo '[{"nameWithOwner": "kuhyx/demo", "isArchived": true}]\'''');
    now += 7 * 3600;
    expect(await tick(), {'dropped': 2});
    expect(loadErrors(world.root), isEmpty);
    expect(tickets().map((one) => one.dropped), [true, true]);
    expect(await tick(), isEmpty);
    expect(File('${world.top}/asked').readAsLinesSync(), hasLength(2));
  });

  test('without GitHub the last answer counts, and a new repo is '
      'alive', () async {
    world.script('bin/gh', 'echo "no network" >&2; exit 1');
    writeJson('${world.root}/archived-repos.json', {
      'kuhyx/*': {
        'answered': 0,
        'asked': 0,
        'said': {'kuhyx/old': true},
      },
    });
    report([_error('one'), _error('two', repo: 'kuhyx/old')]);
    expect(await tick(), {'filed': 1});
    expect(tickets().single.repo, 'kuhyx/demo');
  });

  test('a full computer is one error of the board', () async {
    report([
      _error('x', kind: overloadKind, count: 2, last: '2027-01-02T11:00:00Z'),
    ]);
    report([_error('y', kind: overloadKind, count: 3)], name: 'other');
    await tick();
    expect(tickets().single.repo, 'kuhyx/todoImplementer');
    expect(textOf('todoimplementer:pc-overloaded'), contains('Seen: 5x'));
    expect(
      textOf('todoimplementer:pc-overloaded'),
      contains('Detail: last: demo, it broke at x'),
    );
  });

  test('a broken report stops nothing', () async {
    world.write('${world.top}/state/app-errors/bad.json', '{');
    report([_error('one'), 'no error', _error('two')..remove('count')]);
    expect(await tick(), {'filed': 1});
    expect(warned.single, contains('bad.json: not a version 1'));
  });

  test('a note that cannot be made leaves every error for later', () async {
    report([_error('one')]);
    Future<String> fail(String text) async => throw const TodoError('no');
    expect(await tick(adder: fail), isEmpty);
    expect(entry('demo:one'), isNull);
    expect(warned.single, '1 tickets wait: no');
    expect(await tick(), {'filed': 1});
  });

  test('a lost id is found again by the title', () async {
    report([_error('one')]);
    await tick();
    File('${world.root}/auto-note.json').deleteSync();
    expect(await tick(), isEmpty);
    expect(readJson('${world.root}/auto-note.json'), {'id': _id});
  });

  test('the command of the todo app adds the note', () async {
    world.script('bin/note', 'echo "\$*" > ${world.top}/got; echo "id $_id"');
    final env = {...world.env, 'TODOIMPL_TODO_NOTE': '${world.top}/bin/note'};
    expect(await noteAdder(env)('# A'), _id);
    expect(
      File('${world.top}/got').readAsStringSync(),
      '--text # A --by claude\n',
    );
    final wrong = {...world.env, 'TODOIMPL_MCP_URL': app.url};
    await expectLater(noteAdder(wrong)('# A'), throwsA(isA<TodoError>()));
  });
}
