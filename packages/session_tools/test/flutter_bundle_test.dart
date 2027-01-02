import 'dart:io';

import 'package:session_tools/src/flutter/bundle.dart';
import 'package:session_tools/src/flutter/dealing.dart';
import 'package:test/test.dart';

void main() {
  final here = Directory.current;
  setUp(() {
    Directory.current = Directory.systemTemp.createTempSync('bundle-');
  });
  tearDown(() {
    final folder = Directory.current;
    Directory.current = here;
    folder.deleteSync(recursive: true);
  });

  String put(String path, [String text = 'void main() {}\n']) {
    File(path)
      ..createSync(recursive: true)
      ..writeAsStringSync(text);
    return path;
  }

  test('the files of one config share a program, a golden test does not', () {
    put('test/ui/flutter_test_config.dart');
    final ui = [put('test/ui/a_test.dart'), put('test/ui/b_test.dart')];
    final rest = [for (final n in '123'.split('')) put('test/${n}_test.dart')];
    final golden = put('test/c_test.dart', "matchesGoldenFile('x');");
    final sorted = sortOut([...ui, golden, ...rest]);
    expect(sorted.sets, [rest, ui]);
    expect(sorted.apart, [golden]);
    expect(bundle([golden, rest.first]), isNull);
    expect(bundle([ui.first, rest.first]), isNull);
    expect(
      File(bundle(ui)!).readAsStringSync(),
      contains("import '../../../test/ui/flutter_test_config.dart' as config;"),
    );
  });

  test('a file without the binding keeps the network', () {
    final widget = put('test/a_test.dart', "testWidgets('a', f);");
    final plain = put('test/b_test.dart');
    final text = File(bundle([widget, plain])!).readAsStringSync();
    expect(text, contains("  group('test/a_test.dart', t0.main);"));
    expect(text, contains("  ownNetwork('test/b_test.dart', t1.main);"));
    expect(
      File(bundle([plain, put('test/c_test.dart')])!).readAsStringSync(),
      isNot(contains('ownNetwork')),
    );
  });

  test('files that wait in real time are spread over the parts', () {
    const wait = 'await tester.runAsync(() async {});\n';
    final files = [
      for (var n = 10; n < 22; n++)
        put('test/f${n}_test.dart', n % 4 == 1 ? wait * 4 : ''),
    ];
    final dealt = deal(files, 4);
    expect(dealt.expand((part) => part).toSet(), files.toSet());
    for (final part in dealt) {
      expect(
        part.where((f) => File(f).readAsStringSync().isNotEmpty).length,
        lessThan(2),
      );
    }
  });

  test('a build dir of another run is not taken', () {
    final first = claim(1).single;
    final next = claim(2);
    expect([first.number, ...next.map((build) => build.number)], [0, 1, 2]);
    expect(settings(0), isEmpty);
    expect(settings(2)['XDG_CONFIG_HOME'], endsWith('/build/part2'));
    expect(
      File('build/part2/settings').readAsStringSync(),
      contains('"build-dir":"build/part2"'),
    );
  });
}
