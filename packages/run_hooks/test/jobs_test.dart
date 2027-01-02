import 'dart:io';

import 'package:run_hooks/src/jobs.dart';
import 'package:test/test.dart';

const int _claude = 100;
const int _shell = 200;
const int _hook = 300;

void main() {
  late String root;

  void add(int id, String name, {List<int> children = const [], int up = 1}) {
    Directory('$root/$id/task/$id').createSync(recursive: true);
    File('$root/$id/task/$id/children').writeAsStringSync(children.join(' '));
    File('$root/$id/comm').writeAsStringSync('$name\n');
    File('$root/$id/stat').writeAsStringSync('$id ($name) S $up 0 0\n');
  }

  setUp(() {
    final folder = Directory.systemTemp.createTempSync('jobs');
    addTearDown(() => folder.deleteSync(recursive: true));
    root = folder.path;
    add(_shell, 'sh', children: [_hook], up: _claude);
    add(_hook, 'run_hook', up: _shell);
  });

  Map<String, Object?>? ask([Map<String, Object?> data = const {}]) =>
      stopVerdict(data, Processes(root: root, self: _hook));

  test('a live job blocks the first end of a turn only', () {
    add(_claude, 'claude', children: [_shell, 400]);
    add(400, 'bash', children: [401], up: _claude);
    expect(ask()!['decision'], 'block');
    expect(ask({'stop_hook_active': true}), null);
  });

  test('a job below another program counts', () {
    add(_claude, 'claude', children: [_shell, 500]);
    add(500, 'node', children: [501], up: _claude);
    add(501, 'zsh', up: 500);
    expect(ask(), isNotNull);
  });

  test('a server of Claude is no job', () {
    add(_claude, 'claude', children: [_shell, 500]);
    add(500, 'node', up: _claude);
    expect(ask(), null);
  });

  test('without the processes the turn ends', () {
    expect(stopVerdict({}, Processes(root: '$root/none', self: 1)), null);
  });
}
