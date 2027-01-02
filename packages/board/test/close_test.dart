import 'dart:convert';
import 'dart:io';

import 'package:board/src/errors/close.dart';
import 'package:board/src/errors/ledger.dart';
import 'package:board/src/errors/shipmark.dart';
import 'package:board/src/files.dart';
import 'package:board/src/notes/client.dart';
import 'package:board/src/notes/task.dart';
import 'package:board/src/repos.dart';
import 'package:test/test.dart';

import 'fake_app.dart';

const String _umbrella = '''
Automatic tasks

Umbrella: per-repo
- [ ] kuhyx/alpha (aaaa1111)
- [ ] kuhyx/beta (bbbb2222)
- [-] kuhyx/gamma (cccc3333)
## kuhyx/alpha (aaaa1111)
Fix alpha
Error-Signature: alpha:one
## kuhyx/beta (bbbb2222)
his own words
## kuhyx/gamma (cccc3333)
Error-Signature: gamma:one''';
const String _sections = '''
demo todos

## Fix it
Error-Signature: demo:one
## Mine
do it''';

void main() {
  late FakeApp app;
  late String root;

  Closing closing(String card, {String commit = 'ffffffffffffffff'}) =>
      Closing(TodoClient(app.url, 'token'), root, card, (_) async => commit);

  String state(String key) => loadErrors(root)[key]!['state']! as String;

  setUp(() async {
    app = await FakeApp.start();
    app.notes.addAll({'note1111': _umbrella, 'note2222': _sections});
    root = Directory.systemTemp.createTempSync('board').path;
    writeJson('$root/app-errors.json', {
      for (final key in ['alpha:one', 'gamma:one', 'demo:one'])
        key: {'state': 'ticket', 'repo': 'kuhyx/${key.split(':').first}'},
    });
  });
  tearDown(() async {
    await app.stop();
    Directory(root).deleteSync(recursive: true);
  });

  test('a fixed task gets its tick and its error is shipped', () async {
    expect(await closing('note1111-0').close(['note1111-1'], now: 3), [
      'ticked: aaaa1111-0',
      'alpha:one: shipped at ffffffffffff',
    ]);
    expect(app.notes['note1111'], contains('- [x] kuhyx/alpha'));
    expect(app.closed, isEmpty);
    expect(state('alpha:one'), 'shipped');
    expect(await closing('note1111-0').close(['aaaa1111'], now: 4), [
      'already closed: aaaa1111',
      'alpha:one: already shipped',
    ]);
  });

  test('one wrong name stops all of them before a write', () async {
    for (final (name, why) in [
      ('bbbb2222-0', "kuhy's own work"),
      ('cccc3333-0', 'dropped'),
      ('eeee5555-0', 'no umbrella child'),
      ('note1111-9', 'is an umbrella'),
      ('note2222-0', 'not a part of card'),
    ]) {
      await expectLater(
        closing('note1111-0').close(['aaaa1111', name], now: 1),
        throwsA(
          isA<CloseError>().having((e) => e.message, 'words', contains(why)),
        ),
      );
    }
    expect(app.notes['note1111'], _umbrella);
    expect(state('alpha:one'), 'ticket');
  });

  test('a section of a repo card closes and the ledger names it', () async {
    final card = repoCardId(' Kuhyx/Demo');
    Directory('$root/$card').createSync();
    writeJson('$root/$card/state.json', {
      'cycle': 2,
      'cycle_at': 100,
      'moved_parts': {'old11111-4': 'note2222-0'},
    });
    for (final (name, session) in [('a-50', 'old'), ('a-200', 'new')]) {
      File('$root/$card/$name.stream.jsonl').writeAsStringSync(
        '${jsonEncode({'type': 'result', 'session_id': session})}\n',
      );
    }
    final lines = await closing(card, commit: '').close(['old11111-4'], now: 0);
    expect(lines.first, 'closed: note2222-0');
    expect(lines.last, contains('kept a ticket: kuhyx/demo has no checkout'));
    expect(app.notes['note2222'], contains('## [x] Fix it\nclosed: closed by'));
    final ship = jsonDecode(File('$root/ships.jsonl').readAsStringSync());
    expect(ship, {
      'at': '1970-01-01T00:00:00+00:00',
      'card': card,
      'cycle': 2,
      'kind': 'close',
      'part': 'note2222-0',
      'repo': '',
      'sessions': ['new'],
      'title': 'Fix it',
    });
  });

  test('a new start of the app costs one more session', () async {
    final client = TodoClient(app.url, 'token');
    await client.getTask('note2222');
    app.forget();
    expect((await client.getTask('note2222')).title, 'demo todos');
    expect(app.methods.where((name) => name == 'initialize'), hasLength(2));
  });

  test('no answer and a bad token are not "no such note"', () async {
    app.failures.add(401);
    final asked = closing('note1111-0').close(['aaaa1111'], now: 1);
    await expectLater(
      asked,
      throwsA(predicate((e) => '$e'.contains('token rejected'))),
    );
    final client = TodoClient(app.url, 'token');
    await app.stop();
    for (var i = 0; i < 2; i++) {
      await expectLater(
        client.getTask('note1111'),
        throwsA(isA<UnreachableError>()),
      );
    }
  });

  test('the commit of a clone is the newest one of its origin', () async {
    String git(String folder, List<String> words) {
      final done = Process.runSync('git', [
        for (final set in [
          'user.name=a',
          'user.email=a',
          'core.hooksPath=/',
        ]) ...['-c', set],
        ...words,
      ], workingDirectory: folder);
      expect(done.exitCode, 0, reason: '${done.stderr}');
      return '${done.stdout}'.trim();
    }

    final origin = '$root/up/other/thing';
    Directory(origin).createSync(recursive: true);
    const commit = ['commit', '-q', '--allow-empty', '-m', 'x'];
    git(origin, ['init', '-q', '-b', 'master']);
    git(origin, commit);
    git(root, ['clone', '-q', origin, '$root/src/named-else']);
    git(origin, commit);
    final repos = Repos({'HOME': root});
    final head = await originHead(repos, 'Other/Thing');
    expect(head, git(origin, ['rev-parse', 'HEAD']));
    expect(await originHead(repos, 'other/gone'), isEmpty);
  });
}
