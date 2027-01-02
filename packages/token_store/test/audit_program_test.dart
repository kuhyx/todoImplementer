import 'dart:convert';
import 'dart:io';

import 'package:test/test.dart';
import 'package:token_store/src/audit_program.dart';
import 'package:token_store/src/record.dart';

Json _fixture(String name) =>
    jsonDecode(File('test/fixtures/$name.json').readAsStringSync()) as Json;

/// What the Python audit said of the home of the test:
/// tool/write_audit_answers.py.
final Json _case = _fixture('audit_answers');

// The Python one printed it also when there was a report.
const _leftOut =
    '_No previous report on disk - next run will show a delta._\n\n';

late String _home;
late Map<String, String> _environment;

String _here(Object? text) =>
    '$text'.replaceAll('{HOME}', _home).replaceAll('{FILL}', 'y' * 8100);

Object? _json(String name) =>
    jsonDecode(File('$_home/.claude/token-report/$name').readAsStringSync());

/// What [arguments] print.
Future<String> _ask(
  List<String> arguments, {
  int code = 0,
  Duration readTime = const Duration(minutes: 1),
}) async {
  final out = StringBuffer();
  final prices = ['--prices', '../../server/todoimpl/tokens/prices.json'];
  final all = [...prices, ...arguments];
  final said = runAudit(
    all,
    environment: _environment,
    out: out,
    readTime: readTime,
  );
  expect(await said, code);
  return '$out';
}

void main() {
  final [since as num, until as num] = _case['window']! as List<Object?>;
  final window = ['--since', '$since', '--until', '$until'];

  setUp(() {
    final folder = Directory.systemTemp.createTempSync('token_audit');
    addTearDown(() => folder.deleteSync(recursive: true));
    _home = folder.resolveSymbolicLinksSync();
    _environment = {'HOME': _home};
    final files = _fixture('audit_home').entries.indexed;
    for (final (index, MapEntry(:key, :value)) in files) {
      final bytes = utf8.encode(_here(value));
      File('$_home/$key')
        ..parent.createSync(recursive: true)
        ..writeAsBytesSync(key.endsWith('.gz') ? gzip.encode(bytes) : bytes)
        ..setLastModifiedSync(
          DateTime.fromMillisecondsSinceEpoch(
            ((until - 60 * index) * 1000).round(),
          ),
        );
    }
  });

  test('the report is the one of Python, cold and from the cache', () async {
    final wanted = _here(_case['report']).replaceFirst(_leftOut, '');
    final ask = [...window, '--recommend', '--no-write'];
    expect(await _ask(ask), wanted);
    final kept = Directory('$_home/.cache/todoimpl/audit');
    expect(kept.listSync(recursive: true), isNotEmpty);
    expect(await _ask(ask), wanted);
  });

  test('a run without time left says so, and the next one goes on', () async {
    final ask = [...window, '--recommend', '--no-write'];
    final text = await _ask(ask, code: kExitAgain, readTime: Duration.zero);
    expect(text, isEmpty);
    final kept = Directory('$_home/.cache/todoimpl/audit');
    expect(kept.listSync(recursive: true).whereType<File>(), isNotEmpty);
    final wanted = _here(_case['report']).replaceFirst(_leftOut, '');
    expect(await _ask(ask), wanted);
  });

  test('what one window cut off is not taken for another', () async {
    final middle = '${(since + until) / 2}';
    final ask = ['--since', middle, '--until', '$until', '--no-write'];
    final cold = await _ask(ask);
    expect(
      Directory('$_home/.cache/todoimpl/audit/session-cut').existsSync(),
      isTrue,
    );
    expect(await _ask(ask), cold);
    final wanted = _here(_case['report']).replaceFirst(_leftOut, '');
    expect(await _ask([...window, '--recommend', '--no-write']), wanted);
  });

  test('the snapshot and the notes are the ones of Python', () async {
    await _ask([...window, '--recommend']);
    final wanted = jsonDecode(_here(jsonEncode(_case['snapshot']))) as Json;
    final found = _json('weekly.json')! as Json;
    expect(found..remove('generated'), wanted..remove('generated'));
    expect((_json('notes.json')! as Json)['notes'], _case['notes']);
    final days = Directory('$_home/.claude/token-report/history').listSync();
    expect(days, hasLength(2));
  });

  test('the next window starts where the last one ended', () async {
    final end = '${until + 1}';
    await _ask(window);
    final text = await _ask(['--until', end, '--no-write'], code: kExitNoData);
    expect(text, isEmpty);
  });

  test('the checkup names each surface as Python does', () async {
    final rows = (await _ask(['checkup'])).split('\n');
    final wanted = _here(_case['checkup']).split('\n');
    Iterable<String> table(List<String> lines) =>
        lines.where((line) => line.startsWith('|'));
    expect(table(rows), isNotEmpty);
    expect(table(rows), table(wanted));
  });

  test('a command takes the options on both of its sides', () async {
    await _ask(['notes', '--out', '$_home/other']);
    expect(File('$_home/other/notes.json').existsSync(), isTrue);
    final sizes = jsonDecode(await _ask(['surfaces'])) as Json;
    expect(sizes['CLAUDE.md'], greaterThan(0));
  });

  test('the ledger takes a whole entry and dates it', () async {
    final ledger = File('$_home/.claude/token-report/ledger.jsonl');
    await _ask(['ledger', '{"metric":"usd_per_day","baseline":1.5}']);
    final last = jsonDecode(ledger.readAsLinesSync().last) as Json;
    expect(last.keys, ['date', 'metric', 'baseline']);
    await _ask(['ledger', '{"metric":"usd_per_day"}'], code: 64);
    await _ask(['what'], code: 64);
    expect(ledger.readAsLinesSync(), hasLength(2));
  });
}
