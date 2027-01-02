import 'package:sqlite3/sqlite3.dart';
import 'package:test/test.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/model_group.dart';

void main() {
  late Database db;

  setUp(() {
    db = sqlite3.openInMemory();
    addGroupFunctions(db);
    db
      ..execute('CREATE TABLE snapshots (name, since, until)')
      ..execute(
        "INSERT INTO snapshots VALUES ('week', 5, 9), ('bare', NULL, 1)",
      )
      ..execute('CREATE TABLE meta (key, value)')
      ..execute("INSERT INTO meta VALUES ('ab', '{\"n\": 1}'), ('odd', '[1]')");
  });
  tearDown(() => db.close());

  Filters read(String query) => Filters.read(db, query, 1e9);

  test('30 days up to now when nothing is asked', () {
    final found = read('');
    expect(found.until, 1e9);
    expect(found.since, 1e9 - 30 * 86400);
    expect(found.values.sublist(2), ['', '', '', '', '', -1, -1]);
  });

  test('both days are whole, in local time', () {
    final found = read('from=2026-12-01&to=2026-12-02');
    final first = DateTime(2026, 12).millisecondsSinceEpoch / 1000;
    expect(found.since, first);
    expect(found.until, first + 2 * 86400 - 1);
    expect(read('from=never').since, 1e9 - 30 * 86400);
  });

  test('a snapshot has its own window, when it has one', () {
    final found = read('window=week&from=2026-12-01');
    expect((found.since, found.until), (5.0, 9.0));
    expect(read('window=bare').until, 1e9);
  });

  test('folder, family and scope', () {
    final found = read('cwd=%2Fhome%2Fa//&model=Opus&scope=sub');
    expect(found.rest, ['/home/a', '/home/a', '/home/a', 'Opus', 'Opus', 1, 1]);
    expect(read('scope=each').scope, 'all');
  });

  test('the values of meta', () {
    expect(metaObject(db, 'ab'), {'n': 1});
    expect(metaObject(db, 'odd'), isNull);
    expect(metaOf(db, 'none'), isNull);
  });

  test('a week starts on Monday', () {
    expect(mondayOf('2027-01-02'), '2026-12-28');
    expect(mondayOf('2026-12-28'), '2026-12-28');
  });

  test('the family of a model', () {
    expect(groupOf('claude-opus-5-6'), 'Opus');
    expect(groupOf('anthropic/claude-haiku-5-5'), 'Haiku');
    expect(groupOf('claude-sonnet-5-6:free'), 'Free');
    expect(groupOf('qwen/qwen4'), 'Free');
    expect(groupOf('claude-fable-5-2'), 'claude-fable-5-2');
    expect(groupOf('<synthetic>'), '<synthetic>');
    expect(regroup('{"claude-opus-5-5": 1, "claude-opus-5-6": 0.5, "x": 2}'), {
      'Opus': 1.5,
      'Free': 2.0,
    });
  });

  test('the statements know the families', () {
    final row = db
        .select(
          "SELECT model_group('claude-opus-5-6'), "
          "has_model_group('{\"claude-opus-5-6\": 1}', 'Opus'), "
          "has_model_group(NULL, 'Opus')",
        )
        .single;
    expect(row.values, ['Opus', 1, 0]);
  });
}
