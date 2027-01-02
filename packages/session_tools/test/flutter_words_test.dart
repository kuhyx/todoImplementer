import 'dart:io';

import 'package:session_tools/src/flutter/lcov.dart';
import 'package:session_tools/src/flutter/pick.dart';
import 'package:test/test.dart';

void main() {
  late String folder;

  setUp(() {
    final made = Directory.systemTemp.createTempSync('words');
    addTearDown(() => made.deleteSync(recursive: true));
    folder = made.path;
    for (final name in ['b_test.dart', 'a/c_test.dart', 'a-b/d_test.dart']) {
      File('$folder/$name').createSync(recursive: true);
    }
    File('$folder/help.dart').createSync();
    File('$folder/web_test.dart').writeAsStringSync("@TestOn('browser')\n");
  });

  test('the words give the files and leave the options', () {
    final all = pick(['--name', folder, '-j4', '$folder/./'])!;
    expect(all.options, ['--name', folder, '-j4']);
    expect(all.files, [
      for (final name in ['a/c', 'a-b/d', 'b']) '$folder/${name}_test.dart',
    ]);
    expect(all.leftOut, true);
    final one = pick(['$folder/b_test.dart'])!;
    expect(one.files, ['$folder/b_test.dart']);
    expect(one.leftOut, false);
  });

  test('a run that cannot be cut stays whole', () {
    for (final words in [
      ['--machine'],
      ['-r', 'json'],
      ['--reporter=github'],
      ['$folder/none_test.dart'],
      ['$folder/b_test.dart?line=3'],
    ]) {
      expect(pick(words), null, reason: '$words');
    }
    expect(pick(['-r', 'expanded', folder]), isNotNull);
  });

  test('the coverage of the parts adds up', () {
    File('$folder/1').writeAsStringSync(
      'SF:a\nDA:10,1\nDA:2,0\nLF:2\nend_of_record\nSF:b\nDA:1,0\n',
    );
    File('$folder/2').writeAsStringSync('SF:a\nDA:2,0\nDA:10,4,x\n');
    addUp(['$folder/1', '$folder/2'], '$folder/new/out');
    expect(
      File('$folder/new/out').readAsStringSync(),
      'SF:a\nDA:2,0\nDA:10,5\nLF:2\nLH:1\nend_of_record\n'
      'SF:b\nDA:1,0\nLF:1\nLH:0\nend_of_record\n',
    );
    expect(coveragePath(['--coverage']), 'coverage/lcov.info');
    expect(coveragePath(['--coverage-path', 'x', '-j1']), 'x');
    expect(coveragePath(['--coverage-path=y']), 'y');
  });
}
