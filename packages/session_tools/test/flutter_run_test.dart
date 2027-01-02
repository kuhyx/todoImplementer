import 'dart:convert';
import 'dart:io';

import 'package:session_tools/src/flutter/checked.dart';
import 'package:session_tools/src/flutter/runs.dart';
import 'package:session_tools/src/flutter/seed_key.dart';
import 'package:session_tools/src/flutter/testers.dart';
import 'package:session_tools/src/flutter/view.dart';
import 'package:test/test.dart';

void main() {
  final here = Directory.current;
  late String top;
  setUp(() {
    final made = Directory.systemTemp.createTempSync('run-');
    top = made.resolveSymbolicLinksSync();
    Directory('$top/repo/.git').createSync(recursive: true);
    Directory('$top/repo/app/.dart_tool').createSync(recursive: true);
    Directory.current = '$top/repo/app';
    File('pubspec.yaml').writeAsStringSync('name: app\nversion: 1.0.0+1\n');
    File('.dart_tool/package_config.json').writeAsStringSync(
      jsonEncode({
        'packages': [
          {'name': 'app', 'rootUri': '../'},
          {'name': 'used', 'rootUri': 'file:///cache/used-1'},
          {'name': 'sdk', 'rootUri': 'file:///sdk/packages/sdk'},
        ],
        'pubCache': 'file:///cache',
        'flutterRoot': 'file:///sdk',
        'flutterVersion': '3.50.3',
      }),
    );
  });
  tearDown(() {
    Directory.current = here;
    Directory(top).deleteSync(recursive: true);
  });

  test('both streams go to one file, in their order', () async {
    final run = await start([
      'sh',
      '-c',
      'echo 1; echo 2 >&2; echo 3; cat; exit 7',
    ], output: '$top/out');
    expect(await run.ended, 7);
    expect(run.code, 7);
    expect(readLoose('$top/out'), '1\n2\n3\n');
  });

  test('an error of the compiler is at the start of a line', () {
    expect(isUncompiled('a\nlib/a.dart:41:22: Error: x'), isTrue);
    expect(isUncompiled("  'lib/a.dart:41:22: Error: x"), isFalse);
  });

  test('the view names a package without its version', () {
    final view = View.layOut(top)!;
    expect(view.packages, {'used': '/cache/used-1'});
    expect(view.here, '$top/flutter-view/repo/app');
    expect(view.tester, '/sdk/$kEngine/flutter_tester');
    expect(
      view.real(
        '$top/flutter-view/repo/app/a.dart ../../packages/used/lib/b.dart '
        '$top/flutter-view/packages/other/c.dart',
      ),
      '$top/repo/app/a.dart /cache/used-1/lib/b.dart '
      '$top/flutter-view/packages/other/c.dart',
    );
    Directory('$top/repo/.git').deleteSync();
    expect(View.layOut(top), isNull);
  });

  test('the key of a seed is the one of Python', () {
    const options = ['--no-pub', '--dart-define', 'A=1', '--flavor=x'];
    // `flutter_warm._key(options, fast=...)` in the same folder.
    expect(seedKey(options, isFast: true)!.name, '5b83de9542c1c4bd2a88');
    final slow = seedKey(options, isFast: false)!;
    expect(slow.name, 'feb5e2342d71aadcba80');
    expect(slow.folders, ['.', '.dart_tool/../']);
  });

  test('a program of flutter that asks otherwise stays as it is', () {
    const source = "import 'dart:ffi';\nvoid main() {\ntestPaths = paths;\n}\n";
    expect(withChoice(source), contains('TODOIMPL_TESTER_FILES'));
    expect(withChoice(source.replaceFirst('paths;', 'all;')), isNull);
    expect(withChoice(source.replaceFirst('dart:ffi', 'dart:io')), isNull);
  });
}
