import 'dart:convert';
import 'dart:io';

import 'package:sqlite3/sqlite3.dart';
import 'package:test/test.dart';
import 'package:token_store/src/check_program.dart';

/// The same cases as `tests/tokens/test_tokens_check_window.py`.
void main() {
  late Directory home;

  setUp(() {
    home = Directory.systemTemp.createTempSync('check');
    sqlite3.open('${home.path}/db')
      ..execute('CREATE TABLE turns (ts REAL, usd REAL)')
      ..execute('INSERT INTO turns VALUES (100, 1000), (86500, 1000)')
      ..close();
  });
  tearDown(() => home.deleteSync(recursive: true));

  void snapshot(String name, double usd, {String? made}) =>
      File('${home.path}/history/$name.json')
        ..parent.createSync()
        ..writeAsStringSync(
          jsonEncode({
            'generated': ?made,
            'window': {'since': 0, 'until': 90000},
            'metrics': {'usd_total': usd, 'usd_per_day': usd, 'calls': 2},
          }),
        );

  (int, String) check([List<String> more = const []]) {
    final said = _Said();
    final code = IOOverrides.runZoned(
      () => runCheck([
        ...['--db', '${home.path}/db', '--report-dir', home.path],
        ...more,
      ]),
      stdout: () => said,
      stderr: () => said,
    );
    return (code, '$said');
  }

  test('a number within 1% passes, one further away does not', () {
    snapshot('2026-10-17', 2010, made: '2026-10-17T10:00');
    snapshot('2026-10-16', 2100, made: '2026-10-16T10:00');
    expect(check(), (
      0,
      'usd_total: store 2,000.00 vs snapshot 2,010.00 (0.50%) OK\n'
          'usd_per_day: store 2,000.00 vs snapshot 2,010.00 (0.50%) OK\n'
          'calls: store 2.00 vs snapshot 2.00 (0.00%) OK\n',
    ));
    final (code, text) = check(['--snapshot', '2026-10-16']);
    expect(code, 1);
    expect(text, contains('(4.76%) FAIL'));
  });

  test('without a snapshot it says so', () {
    expect(check().$1, 1);
    expect(check().$2, contains('missing snapshot or store'));
    expect(check(['--nothing']).$1, 2);
  });
}

class _Said implements Stdout {
  final StringBuffer _text = StringBuffer();

  @override
  void writeln([Object? object = '']) => _text.writeln(object);

  @override
  String toString() => '$_text';

  @override
  Object? noSuchMethod(Invocation invocation) => null;
}
