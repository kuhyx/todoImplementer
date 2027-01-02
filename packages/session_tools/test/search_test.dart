import 'dart:io';

import 'package:session_tools/src/places.dart';
import 'package:session_tools/src/search.dart';
import 'package:session_tools/src/system.dart';
import 'package:test/test.dart';

void main() {
  late String home;
  late String places;

  setUp(() {
    final made = Directory.systemTemp.createTempSync('search');
    addTearDown(() => made.deleteSync(recursive: true));
    home = '${made.path}/home';
    places = made.path;
    for (final name in [
      ...['src/a', 'src/a/build', 'src/a/node_modules/m', 'src/a/.git'],
      '.cache/c',
    ]) {
      File('$home/$name/x.txt')
        ..createSync(recursive: true)
        ..writeAsStringSync('needle\n');
    }
  });

  Search search(String tool, List<String> words) =>
      Search(tool, words, home: home, current: home);

  /// What the real program finds with the words of the plan.
  Set<String> found(String tool, List<String> words) {
    final asked = search(tool, words);
    expect(asked.isWide, true);
    final names = asked.skipped;
    final done = Process.runSync(
      '/usr/bin/$tool',
      names.isEmpty ? words : asked.without(names),
    );
    expect(done.stderr, '');
    return {
      for (final line in '${done.stdout}'.trim().split('\n'))
        line.replaceFirst('$home/', ''),
    };
  }

  test('a find leaves the junk out, but not what it asks for', () {
    for (final words in [
      ['-name', 'x.txt'],
      ['-name', 'x.txt', '-print'],
      ['-type', 'f', '-o', '-name', 'nothing'],
      ['-maxdepth', '5', '-name', 'x.txt'],
      ['-name', 'x.txt', '-not', '-path', '*/build/*'],
      ['-type', 'f', '-name', 'x.txt', '-exec', 'echo', '{}', ';'],
    ]) {
      expect(found('find', [home, ...words]), {'src/a/x.txt'});
    }
    expect(found('find', [home, '-path', '*/build/*', '-type', 'f']), {
      'src/a/build/x.txt',
    });
    expect(found('find', [home, '-type', 'd', '-name', 'node_modules']), {
      'src/a/node_modules',
    });
    expect(found('find', ['$home/.cache', '-name', 'x.txt']), {
      '.cache/c/x.txt',
    });
  });

  test('a grep leaves the junk out', () {
    for (final flags in [
      ['-rl'],
      ['-r', '-l'],
      ['-l', '--recursive'],
      ['-rlI', '--include=*.txt'],
      ['-rle'],
    ]) {
      expect(found('grep', [...flags, 'needle', home]), {'src/a/x.txt'});
    }
  });

  test('only a search from a wide folder down is wide', () {
    for (final (tool, words) in [
      ('grep', ['-n', '/', 'file']),
      ('grep', ['-rn', '/', 'server']),
      ('find', ['/', '-maxdepth', '2']),
      ('find', ['src/a', '-name', 'x']),
    ]) {
      expect(search(tool, words).isWide, false, reason: '$words');
    }
    expect(search('grep', ['-rn', 'x', '/']).isWide, true);
    expect(search('find', ['-H', './src/a/..']).isWide, true);
  });

  test('a find that deletes skips nothing; a program file is in `build`', () {
    expect(search('find', [home, '-delete']).skipped, isEmpty);
    expect(
      search('find', ['/', '-name', 'app*.apk']).skipped,
      isNot(contains('build')),
    );
    expect(
      search('find', ['/', '-name', 'app*.txt']).skipped,
      contains('build'),
    );
  });

  test('the third search waits and then runs without a place', () {
    final held = [for (var i = 0; i < 2; i++) takePlace(places, wait: .zero)!];
    const wait = Duration(milliseconds: 300);
    expect(takePlace(places, wait: wait), null);
    giveLock(held.first);
    expect(takePlace(places, wait: .zero), isNotNull);
  });

  test('the program becomes the real one, and its place stays taken', () async {
    final said = File('$places/said')..createSync();
    Future<ProcessResult> run(String command) => Process.run(
      'bash',
      [
        '-c',
        command,
        ...[Platform.resolvedExecutable, 'bin/wide_search.dart', places, home],
      ],
      environment: {'HOME': home, 'TODOIMPL_ERR': said.path},
    );

    const count =
        r'"$0" "$1" "$2" find "$3" -name x.txt -exec '
        r'sh -c "flock -n $2/search.lock.0 true; echo \$?; '
        r'echo \$TODOIMPL_SEARCH" ";" 2>/dev/null';
    expect((await run(count)).stdout, '1\n1\n');
    expect(said.readAsStringSync(), contains('this find skips node_modules, '));

    const words = r'''printf 'żółw\n' | "$0" "$1" "$2" grep -o -e żół -e "" ''';
    expect((await run(words)).stdout, 'żół\n');

    // SIGPIPE ends it again.
    const pipe =
        r'"$0" "$1" "$2" grep "" /dev/zero --null-data -a | head -c 1 '
        r'>/dev/null; echo ${PIPESTATUS[0]}';
    expect((await run(pipe)).stdout, '141\n');
  });
}
