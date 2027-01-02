import 'dart:convert';

import 'package:run_hooks/run_hooks.dart';
import 'package:run_hooks/src/reasons.dart';
import 'package:test/test.dart';

/// Why the hook [name] refuses a call of Bash; null lets it run.
Future<String?> _why(String name, Object? input) async {
  final said = await runHook(
    name,
    Stream.value(utf8.encode(input is String ? input : jsonEncode(input))),
    const {},
  );
  if (said == null) return null;
  final output = jsonDecode(said) as Map<String, Object?>;
  final inner = output['hookSpecificOutput']! as Map<String, Object?>;
  expect(inner['permissionDecision'], 'deny');
  return inner['permissionDecisionReason']! as String;
}

Map<String, Object?> _bash(String command, {bool? aside}) => {
  'tool_input': {'command': command, 'run_in_background': ?aside},
};

void main() {
  const deletes = [
    'cd wt && rm -rf build ~/.pub-cache/hosted/pub.dev && flutter pub get',
    r'rm -r $HOME/.gradle/caches',
    r'rm -rf "${HOME}/.npm/_cacache"',
    'rm -rf /home/kuhy/.cargo/registry',
    'true; rm -f ~/.m2/repository/x.jar',
    'fvm dart pub cache clean',
  ];
  for (final command in deletes) {
    test('a shared cache stays: $command', () async {
      expect(await _why('cache_guard', _bash(command)), kSharedCache);
    });
  }

  const names = [
    'cd /x && git config user.email "test@example.com"',
    'git -C wt config --local user.email a@b.c',
    "git config --global user.name 'Someone'",
  ];
  for (final command in names) {
    test('the author stays: $command', () async {
      expect(await _why('cache_guard', _bash(command)), kIdentity);
    });
  }

  const free = [
    'rm -rf build .dart_tool node_modules',
    'rm -rf /home/kuhy/.cache/todoImplementer/a0aa663f-0/wt/build',
    r'PUB_CACHE=$PWD/.pub-cache flutter pub get',
    'rm -rf ./.gradle-home ~/.gradlew-notes.txt',
    'git config user.email 2>/dev/null || echo none',
    'git -c user.name=T -c user.email=t@x commit -qm x',
    'git config --unset user.email',
  ];
  for (final command in free) {
    test('this is free: $command', () async {
      expect(await _why('cache_guard', _bash(command)), null);
    });
  }

  test('a job goes to run_job, and a wait is refused', () async {
    expect(await _why('bash_bg', _bash('make', aside: true)), kUseRunJob);
    expect(await _why('bash_bg', _bash('Xvfb :99 & sleep 2')), kWaits);
    expect(await _why('bash_bg', _bash('tail --pid 4 x')), kWaits);
    expect(await _why('bash_bg', _bash('make sleeper', aside: false)), null);
  });

  test('input that no hook knows lets the call run', () async {
    for (final input in ['', 'x', '[]', '{}', '{"tool_input":1}']) {
      for (final name in ['bash_bg', 'cache_guard', 'shrink_read', 'what']) {
        expect(await _why(name, input), null, reason: '$name $input');
      }
    }
  });
}
