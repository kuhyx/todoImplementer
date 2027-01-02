/// The layout of the store in SQLite.
///
/// The raw tables (`files` to `commits`) hold what one transcript said and are
/// written anew when it changes. They stay when the transcript is gone: Claude
/// Code deletes its files, and to outlive that is what the store is for. The
/// summary tables come from the raw ones and may be built again at any time.
library;

import 'dart:io';

import 'package:sqlite3/sqlite3.dart';

/// The version of the layout.
const int kSchemaVersion = 3;

/// The store is over 1 GB: with the 2 MB of cache that SQLite takes, each row
/// that is replaced reads its pages from the disk again.
const int kWriteCacheKb = 256 * 1024;

const String _raw = '''
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS files(
    path TEXT PRIMARY KEY, key TEXT, size INT, mtime REAL);
CREATE TABLE IF NOT EXISTS sessions(
    key TEXT PRIMARY KEY, session_id TEXT, main_key TEXT, cwd TEXT,
    agent_type TEXT, description TEXT, spawn_tool_use_id TEXT,
    parent_agent_id TEXT, agent_model TEXT, first_ts REAL, last_ts REAL,
    final_tag TEXT);
CREATE INDEX IF NOT EXISTS sessions_main ON sessions(main_key);
CREATE TABLE IF NOT EXISTS turns(
    key TEXT, main_key TEXT, is_sub INT, cwd TEXT, ts REAL, day TEXT,
    model TEXT, usd REAL, context INT, prompt_idx INT, input INT,
    cache_write INT, cache_read INT, output INT);
CREATE INDEX IF NOT EXISTS turns_key ON turns(key);
CREATE INDEX IF NOT EXISTS turns_main ON turns(main_key);
CREATE INDEX IF NOT EXISTS turns_day ON turns(day);
CREATE TABLE IF NOT EXISTS prompts(
    key TEXT, idx INT, ts REAL, prompt_id TEXT, text TEXT);
CREATE INDEX IF NOT EXISTS prompts_key ON prompts(key);
CREATE TABLE IF NOT EXISTS tool_use(
    key TEXT, prompt_idx INT, name TEXT, calls INT, result_tokens INT,
    usd REAL, carry_usd REAL);
CREATE INDEX IF NOT EXISTS tool_use_key ON tool_use(key);
CREATE TABLE IF NOT EXISTS agent_calls(
    key TEXT, tool_use_id TEXT, agent_id TEXT, prompt_idx INT, ts REAL,
    description TEXT, subagent_type TEXT, model TEXT, result_ts REAL,
    status TEXT);
CREATE INDEX IF NOT EXISTS agent_calls_key ON agent_calls(key);
CREATE TABLE IF NOT EXISTS activity(key TEXT, start REAL, end REAL);
CREATE INDEX IF NOT EXISTS activity_key ON activity(key);
CREATE TABLE IF NOT EXISTS sent_messages(key TEXT, ts REAL, to_agent TEXT);
CREATE TABLE IF NOT EXISTS lever_tables(key TEXT, ts REAL, markdown TEXT);
CREATE TABLE IF NOT EXISTS commits(
    key TEXT, prompt_idx INT, ts REAL, end_ts REAL, sha TEXT, repo TEXT);
CREATE TABLE IF NOT EXISTS calls(
    key TEXT, main_key TEXT, is_sub INT, cwd TEXT, model TEXT, ts REAL,
    day TEXT, prompt_idx INT, end_ts REAL, name TEXT, family TEXT,
    target TEXT, sig TEXT, batch INT, result_tokens INT, images INT,
    is_error INT, error_kind TEXT, create_usd REAL, carry_usd REAL,
    carry_calls INT);
CREATE INDEX IF NOT EXISTS calls_key ON calls(key);
CREATE INDEX IF NOT EXISTS calls_ts ON calls(ts);
CREATE TABLE IF NOT EXISTS marks(
    key TEXT, main_key TEXT, is_sub INT, cwd TEXT, model TEXT, ts REAL,
    day TEXT, prompt_idx INT, kind TEXT, name TEXT, detail TEXT, count INT,
    tokens INT, extra INT, duration_ms INT, retry_usd REAL, create_usd REAL,
    carry_usd REAL, carry_calls INT);
CREATE INDEX IF NOT EXISTS marks_key ON marks(key);
CREATE INDEX IF NOT EXISTS marks_ts ON marks(ts);
CREATE TABLE IF NOT EXISTS turn_detail(
    key TEXT, main_key TEXT, is_sub INT, cwd TEXT, model TEXT, ts REAL,
    day TEXT, prompt_idx INT, latency_s REAL, cw_1h INT, cw_5m INT,
    out_text INT, out_tool INT, out_think INT, tool_calls INT);
CREATE INDEX IF NOT EXISTS turn_detail_key ON turn_detail(key);
CREATE INDEX IF NOT EXISTS turn_detail_ts ON turn_detail(ts);
CREATE TABLE IF NOT EXISTS session_commits(
    sha TEXT PRIMARY KEY, repo TEXT, ts REAL, key TEXT, prompt_idx INT);
''';

const String _derived = '''
CREATE TABLE IF NOT EXISTS session_summary(
    key TEXT PRIMARY KEY, cwd TEXT, title TEXT, first_ts REAL, last_ts REAL,
    wall_s REAL, active_s REAL, usd REAL, usd_main REAL, usd_sub REAL,
    calls INT, prompts INT, subagents INT, models TEXT, final_tag TEXT);
CREATE TABLE IF NOT EXISTS prompt_summary(
    key TEXT, idx INT, ts REAL, text TEXT, usd_own REAL, usd_sub REAL,
    active_s REAL, wall_s REAL, calls INT);
CREATE INDEX IF NOT EXISTS prompt_summary_key ON prompt_summary(key);
CREATE TABLE IF NOT EXISTS subagent_link(
    sub_key TEXT PRIMARY KEY, main_key TEXT, prompt_idx INT, depth INT,
    description TEXT, agent_type TEXT, model TEXT, usd REAL, calls INT,
    first_ts REAL, last_ts REAL, wall_s REAL, active_s REAL);
CREATE INDEX IF NOT EXISTS subagent_link_main ON subagent_link(main_key);
CREATE TABLE IF NOT EXISTS commit_verdicts(
    sha TEXT PRIMARY KEY, repo TEXT, ts REAL, added INT, kept INT,
    verdict TEXT);
CREATE VIEW IF NOT EXISTS daily AS
    SELECT day, SUM(usd) AS usd, COUNT(*) AS calls,
        SUM(CASE WHEN is_sub THEN usd ELSE 0 END) AS usd_sub,
        SUM(CASE WHEN model LIKE '%opus%' THEN usd ELSE 0 END) AS usd_opus,
        SUM(CASE WHEN context > 300000 THEN usd ELSE 0 END) AS usd_over
    FROM turns GROUP BY day;
''';

const String _others = '''
CREATE TABLE IF NOT EXISTS snapshots(
    name TEXT PRIMARY KEY, generated TEXT, since REAL, until REAL,
    metrics TEXT);
CREATE TABLE IF NOT EXISTS levers(
    source TEXT, date TEXT, lever TEXT, metric TEXT, baseline REAL,
    predicted REAL, actual REAL, lower_is_better INT, status TEXT,
    outcome TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS aggregate_sessions(
    session_id TEXT PRIMARY KEY, source TEXT, day TEXT, started REAL,
    cwd TEXT, title TEXT, input INT, cache_write INT, cache_read INT,
    output INT, api_turns INT, records INT, usd_est REAL);
CREATE TABLE IF NOT EXISTS prompt_activity(day TEXT PRIMARY KEY, prompts INT);
CREATE TABLE IF NOT EXISTS events(source TEXT, ts REAL, kind TEXT, detail TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS events_once ON events(source, ts, kind, detail);
CREATE TABLE IF NOT EXISTS context_files(
    path TEXT PRIMARY KEY, kind TEXT, standing TEXT, size_limit INT);
CREATE TABLE IF NOT EXISTS context_sizes(
    path TEXT, ts REAL, bytes INT, source TEXT, PRIMARY KEY (path, ts, source));
CREATE TABLE IF NOT EXISTS estimates(session_id TEXT PRIMARY KEY, est_calls INT);
''';

/// One row for each assignment of the A/B test that could be joined.
const String kAbRows = '''
CREATE TABLE IF NOT EXISTS ab_rows(
    tool_use_id TEXT PRIMARY KEY, arm TEXT, key TEXT, main_key TEXT, is_sub INT,
    cwd TEXT, model TEXT, ts REAL, usd REAL, duration_s REAL, redo INT,
    followup INT, error INT, correction INT, tag TEXT);
''';

/// What takes a store from the version before to this one. A store is never
/// deleted for a new layout: the rows of deleted transcripts cannot come back.
const Map<int, List<(String table, String column, String type)>> _migrations = {
  2: [('commits', 'end_ts', 'REAL')],
  3: [('agent_calls', 'result_ts', 'REAL'), ('agent_calls', 'status', 'TEXT')],
};

/// Another version wrote the store, newer than this code or unknown.
class SchemaException implements Exception {
  /// The store says [found].
  const new(this.found);

  /// What the store says.
  final Object? found;

  @override
  String toString() => 'store schema $found; this code knows $kSchemaVersion';
}

/// Opens the store to write, makes the missing tables and brings it up to date.
///
/// Throws a [SchemaException].
Database openStore(String path) {
  File(path).parent.createSync(recursive: true);
  final db = sqlite3.open(path);
  try {
    db.execute('PRAGMA busy_timeout=5000');
    final stored = _storedVersion(db);
    db.execute(_raw + _derived + _others);
    if (stored != null) _migrate(db, stored);
    db
      ..execute('PRAGMA journal_mode=WAL')
      ..execute('PRAGMA cache_size=-$kWriteCacheKb');
    setMeta(db, 'schema', '$kSchemaVersion');
    return db;
  } on Object {
    db.close();
    rethrow;
  }
}

/// Keeps one [value] under [key].
void setMeta(Database db, String key, String value) =>
    db.execute('INSERT OR REPLACE INTO meta VALUES (?, ?)', [key, value]);

/// The value under [key]; null when there is none.
String? metaOf(Database db, String key) =>
    db
            .select('SELECT value FROM meta WHERE key = ?', [key])
            .firstOrNull
            ?.columnAt(0)
        as String?;

/// Runs [work] in one transaction, so a killed pass leaves the store whole.
Future<T> inTransaction<T>(Database db, Future<T> Function() work) async {
  db.execute('BEGIN');
  try {
    final result = await work();
    db.execute('COMMIT');
    return result;
  } on Object {
    db.execute('ROLLBACK');
    rethrow;
  }
}

int? _storedVersion(Database db) {
  final tables = db.select(
    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'meta'",
  );
  if (tables.isEmpty) return null;
  final text = metaOf(db, 'schema');
  final version = int.tryParse(text ?? '');
  if (version == null) throw SchemaException(text);
  if (version > kSchemaVersion) throw SchemaException(version);
  return version;
}

void _migrate(Database db, int stored) {
  for (var step = stored + 1; step <= kSchemaVersion; step++) {
    for (final (table, column, type) in _migrations[step] ?? const []) {
      final columns = db.select('PRAGMA table_info($table)');
      if (columns.any((row) => row['name'] == column)) continue;
      db.execute('ALTER TABLE $table ADD COLUMN $column $type');
    }
  }
}
