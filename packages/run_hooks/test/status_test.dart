import 'dart:convert';
import 'dart:io';

import 'package:run_hooks/src/processes.dart';
import 'package:run_hooks/src/status.dart';
import 'package:test/test.dart';

typedef _One = ({int id, String name});
typedef _Above = List<_One>;

const String _tmux = '/tmp/tmux-1000/todoimpl,10,29';
const _One _shell = (id: 30, name: 'zsh');
const _One _claude = (id: 20, name: 'claude');
const _One _nested = (id: 28, name: 'claude');
const _One _server = (id: 10, name: 'tmux: server');

void main() {
  late String folder;
  late DateTime now;
  late Map<String, String> environment;

  setUp(() {
    final made = Directory.systemTemp.createTempSync('status');
    addTearDown(() => made.deleteSync(recursive: true));
    folder = made.path;
    now = DateTime(2027);
    environment = {'TODOIMPL_RUN_DIR': folder};
  });

  void send(String kind, String session, [Map<String, Object?>? more]) {
    noteEvent(
      {
        'hook_event_name': kind,
        'session_id': session,
        'transcript_path': '$folder/$session.jsonl',
        ...?more,
      },
      environment,
      processes: const Processes(root: '/none'),
      now: now,
    );
  }

  Map<String, Object?> stored() =>
      jsonDecode(File('$folder/term.json').readAsStringSync())
          as Map<String, Object?>;

  const cases = <(String, _Above, String?, bool)>[
    ('of the card', [_shell, _claude, _server], _tmux, true),
    ('nested', [_shell, _nested, _claude, _server], _tmux, false),
    ('detached', [_shell, _nested], _tmux, false),
    ('in its own tmux', [_nested, _server], '/tmp/t/cc-lens,10,0', false),
    ('without tmux', [_shell, _claude], null, true),
    ('without processes', [], _tmux, true),
  ];
  for (final (name, above, tmux, own) in cases) {
    test('a Claude $name', () => expect(isOwn(above, tmux), own));
  }

  test('the processes above come nearest first', () {
    void add(int id, String name, int parent) => File('$folder/$id/stat')
      ..createSync(recursive: true)
      ..writeAsStringSync('$id ($name) S $parent 1 1');
    add(40, 'run_hook', 30);
    add(30, 'tmux: server) x', 20);
    add(20, 'claude', 1);
    expect(Processes(root: folder, self: 40).above, [
      (id: 30, name: 'tmux: server) x'),
      _claude,
    ]);
  });

  test('the words of kuhy are there until the next prompt', () {
    send('UserPromptSubmit', 'a', {'prompt': " Yes, we're done!\n"});
    expect(stored(), contains('done_word_at'));
    send('UserPromptSubmit', 'a', {'prompt': 'yes we are done, but'});
    expect(stored(), isNot(contains('done_word_at')));
  });

  test('a Claude that handed off changes nothing', () {
    File('$folder/old.jsonl').createSync();
    send('SessionStart', 'old');
    send('SessionStart', 'new');
    final before = stored();
    now = now.add(const Duration(seconds: 5));
    send('Stop', 'old');
    expect(stored(), before);
    // The transcript of the new one never came: the file was wrong.
    now = now.add(const Duration(minutes: 1));
    send('Stop', 'old');
    expect(stored()['session_id'], 'old');
  });

  test('the end of a turn says what still runs', () {
    send('Stop', 'a', {
      'last_assistant_message': '🙂' * 5000,
      'background_tasks': [
        {'type': 'shell'},
      ],
      'session_crons': [1],
    });
    expect(stored()['background'], ['shell', 'timer']);
    expect(stored()['last_message'], '🙂' * 4000);
    send('Stop', 'a');
    expect(stored()['background'], null);
  });

  test('an old session gets the environment of the board', () {
    final target = File('$folder/env');
    environment['CLAUDE_ENV_FILE'] = target.path;
    send('SessionStart', 'a');
    expect(target.existsSync(), false);
    File('$folder/term-env.sh').createSync();
    send('SessionStart', 'a');
    expect(target.readAsStringSync(), '. $folder/term-env.sh\n');
  });
}
