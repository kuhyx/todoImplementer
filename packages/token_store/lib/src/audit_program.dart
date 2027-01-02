/// The command line of the audit. Python: `tokens/audit/__main__.py`.
library;

import 'dart:io';

import 'package:args/args.dart';
import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/audit/axes.dart';
import 'package:token_store/src/audit/cache.dart';
import 'package:token_store/src/audit/checkup.dart';
import 'package:token_store/src/audit/dollars.dart';
import 'package:token_store/src/audit/model.dart';
import 'package:token_store/src/audit/notes.dart';
import 'package:token_store/src/audit/reader.dart';
import 'package:token_store/src/audit/recommend.dart';
import 'package:token_store/src/audit/records.dart';
import 'package:token_store/src/audit/report.dart';
import 'package:token_store/src/audit/review.dart';
import 'package:token_store/src/audit/surfaces.dart';
import 'package:token_store/src/audit/unused.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/history.dart';
import 'package:token_store/src/models.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/places.dart';
import 'package:token_store/src/pool.dart';
import 'package:token_store/src/prices.dart';
import 'package:token_store/src/record.dart';

/// The parts do not add up to the whole: a session was lost or counted twice.
const int kExitDrift = 2;

/// There is no transcript with usage in the window.
const int kExitNoData = 3;

/// The time was over: the same command again reads on where this one stopped.
const int kExitAgain = 75;

// No call may take over 60 s, and a first run has gigabytes to read: this long
// it starts on more files, the rest of the time is for the last ones and the
// report.
const Duration _readTime = Duration(seconds: 40);

const double _maxDrift = 0.01;
const int _day = 86400;
const int _pool = 64;

// The calls and the weighted tokens of a week, when the last report has none.
const int _usualTurns = 44311;
const int _usualTotal = 1230346533;

ArgParser _options() => ArgParser()
  ..addOption('root', help: 'the transcripts')
  ..addOption('out', help: 'the folder of the report')
  ..addOption(
    'prices',
    help: 'the price table',
    defaultsTo: 'server/todoimpl/tokens/prices.json',
  );

ArgParser _parser() => _options()
  ..addOption('days', defaultsTo: '7', help: 'the window of the first run')
  ..addOption('since', help: 'its start in unix seconds; else the last end')
  ..addOption('until', help: 'its end in unix seconds; else now')
  ..addFlag('json', negatable: false, help: 'print the snapshot')
  ..addFlag('recommend', negatable: false, help: 'add the levers that fit')
  ..addFlag('write', defaultsTo: true, help: 'write the report')
  ..addCommand('checkup', ArgParser())
  ..addCommand('ledger', ArgParser())
  ..addCommand('surfaces', ArgParser())
  ..addCommand('notes', _options());

double? _number(ArgResults found, String name) => switch (found.option(name)) {
  null => null,
  final text => double.parse(text),
};

Stream<AuditSession> _sessions(
  List<MarkedFile> files,
  String root,
  Window window,
  AuditCache cache,
) => mapAside(
  files,
  (file) => readSession(file, root, window, cache),
  pool: _pool,
  until: cache.until,
);

List<MarkedFile> _newestFirst(Map<String, FileMark> files, double since) =>
    <MarkedFile>[
      for (final MapEntry(:key, :value) in files.entries)
        if (changedOf(value.nanos) >= since) (path: key, mark: value),
    ]..sort((a, b) {
      final order = changedOf(b.mark.nanos).compareTo(changedOf(a.mark.nanos));
      return order != 0
          ? order
          : PythonPath(b.path).compareTo(PythonPath(a.path));
    });

void _write(String path, String text) => File(path)
  ..parent.createSync(recursive: true)
  ..writeAsStringSync(text);

/// Keeps [snapshot] and never writes over another.
void _keep(Json snapshot, String folder, DateTime now) {
  final text = now.toUtc().toIso8601String();
  final day = '$folder/history/${text.substring(0, 10)}';
  final time = text.substring(11, 19).replaceAll(':', '');
  final isFirst = !File('$day.json').existsSync();
  _write(
    isFirst ? '$day.json' : '$day-$time.json',
    pythonJsonEncode(snapshot, indent: 2),
  );
}

/// What a command works with.
typedef _Setting = ({
  Places places,
  AuditCache cache,
  String prices,
  StringSink out,
});

Future<int> _audit(ArgResults found, _Setting setting) async {
  final (:places, :cache, :prices, :out) = setting;
  final clock = Stopwatch()..start();
  final book = PriceBook.load(prices);
  final now = DateTime.now();
  final before = snapshotsOf(places.report).lastOrNull?.data;
  final until = _number(found, 'until') ?? secondsOf(now);
  final since =
      _number(found, 'since') ??
      doubleOf(objectOf(before?['window'])?['until']) ??
      until - double.parse(found.option('days')!) * _day;
  final window = (since, until);
  final files = await findMarks(places.root);
  final sessions = [
    await for (final session in _sessions(
      _newestFirst(files, since),
      places.root,
      window,
      cache,
    ))
      if (session.turns.isNotEmpty) session,
  ];
  cache.prune(now);
  if (sessions.isEmpty) {
    stderr.writeln('No transcripts with usage data under ${places.root}');
    return kExitNoData;
  }
  final axes = Axes(sessions);
  final dollars = Dollars(
    sessions,
    book,
    home: places.home,
    cheap: newestModel('sonnet', places.models),
  );
  final costs = await noteCosts(
    places,
    book,
    files,
    cache,
    sessions: sessions,
    since: since,
  );
  if (costs == null) stderr.writeln('notes: skipped, no BACKLOG.md');
  final metrics = {
    ...dollars.metrics,
    ...tokenMetrics(axes, surfacesOf(places), dollars.days),
    if (costs != null) ...noteMetrics(costs, sessions, window, book),
  };
  List<Lever>? levers;
  if (found.flag('recommend')) {
    final usage = await usageOf(places, files, cache, secondsOf(now));
    levers = leversFor(
      metrics,
      comparable(before),
      servers: [
        for (final row in usage.servers)
          if (isDead(row)) row.name,
      ],
      skills: [
        for (final row in usage.skills)
          if (isDead(row)) row.name,
      ],
    );
  }
  final snapshot = {
    ...snapshotOf(axes, window, sessions.length, now),
    'v': kSnapshotVersion,
    'effective_window': {'since': dollars.earliest, 'until': dollars.latest},
    'metrics': metrics,
    if (levers != null) 'levers': [for (final one in levers) leverJson(one)],
  };
  final text = [
    ...reportLines(axes, sessions, window),
    ...['', ...dollars.render()],
    ...['', ...reviewLines(metrics, before, ledgerOf(places.report))],
    if (levers != null) ...[
      ...['', '## Candidate levers (rule-based)', ''],
      ...leverLines(levers),
    ],
    if (costs != null) ...['', ...noteLines(costs, metrics, window)],
    '',
  ].join('\n');
  if (found.flag('write')) {
    _write('${places.report}/WEEKLY.md', text);
    _write(
      '${places.report}/weekly.json',
      pythonJsonEncode(snapshot, indent: 2),
    );
    _keep(snapshot, places.report, now);
    if (costs != null) _writeNotes(costs, places);
    stderr.writeln('Wrote ${places.report}/WEEKLY.md');
  }
  out.write(found.flag('json') ? pythonJsonEncode(snapshot, indent: 2) : text);
  final took = pythonFixed(clock.elapsedMilliseconds / 1000, 2);
  stderr.writeln('Analysed ${sessions.length} sessions in ${took}s');
  final drift = driftOf(axes.totals, sessions);
  if (drift <= _maxDrift) return 0;
  stderr.writeln(
    'RECONCILIATION FAILED: the sessions differ from the raw usage by'
    ' ${percentOf(drift, 2)} (limit ${percentOf(_maxDrift)})',
  );
  return kExitDrift;
}

void _writeNotes(NoteCosts costs, Places places) => _write(
  '${places.report}/notes.json',
  pythonJsonEncode(notesJson(costs.rows, secondsOf(DateTime.now())), indent: 1),
);

Future<int> _notes(_Setting setting) async {
  final (:places, :cache, :prices, out: _) = setting;
  final costs = await noteCosts(
    places,
    PriceBook.load(prices),
    await findMarks(places.root),
    cache,
  );
  if (costs == null) {
    stderr.writeln('notes: skipped, no BACKLOG.md');
    return 0;
  }
  _writeNotes(costs, places);
  stderr.writeln('Wrote ${places.report}/notes.json');
  return 0;
}

Future<int> _checkup(List<String> rest, _Setting setting) async {
  final (:places, :cache, prices: _, :out) = setting;
  final usage = await usageOf(
    places,
    await findMarks(places.root),
    cache,
    secondsOf(DateTime.now()),
  );
  int number(int at, int other) =>
      rest.length > at ? int.parse(rest[at]) : other;
  final lines = checkupLines(
    surfacesOf(places),
    usage,
    turns: number(0, _usualTurns),
    total: number(1, _usualTotal),
  );
  out.write(lines.join('\n'));
  return 0;
}

/// Adds a line about one applied lever; a day that it lacks is today.
int _ledger(List<String> rest, Places places) {
  final entry = rest.length == 1 ? loadLine(rest.single) : null;
  if (entry == null ||
      !entry.containsKey('metric') ||
      !entry.containsKey('baseline')) {
    throw const FormatException(
      'usage: ledger {"lever": ..., "metric": ..., "baseline": ...}',
    );
  }
  final day = DateTime.now().toUtc().toIso8601String().substring(0, 10);
  File('${places.report}/ledger.jsonl')
    ..parent.createSync(recursive: true)
    ..writeAsStringSync(
      '${pythonJsonEncode({'date': day, ...entry})}\n',
      mode: FileMode.append,
    );
  return 0;
}

/// Runs the audit, or the command that [arguments] name, and writes what it
/// says to [out].
Future<int> runAudit(
  List<String> arguments, {
  Map<String, String>? environment,
  StringSink? out,
  Duration readTime = _readTime,
}) async {
  final around = environment ?? Platform.environment;
  final parser = _parser();
  try {
    final all = parser.parse(arguments);
    final found = all.command ?? all;
    String? named(String name) =>
        found.options.contains(name) && found.wasParsed(name)
        ? found.option(name)
        : all.option(name);
    final places = Places(
      around['HOME'] ?? '',
      environment: around,
      root: named('root'),
      report: named('out'),
    );
    final setting = (
      places: places,
      cache: AuditCache.of(around, until: DateTime.now().add(readTime)),
      prices: named('prices')!,
      out: out ?? stdout,
    );
    final takesMore = const ['checkup', 'ledger'].contains(found.name);
    if (found.rest.isNotEmpty && !takesMore) {
      throw FormatException('unknown: ${found.rest.join(' ')}');
    }
    switch (found.name) {
      case 'checkup':
        return await _checkup(found.rest, setting);
      case 'ledger':
        return _ledger(found.rest, places);
      case 'notes':
        return await _notes(setting);
      case 'surfaces':
        setting.out.writeln(
          pythonJsonEncode({
            for (final surface in surfacesOf(places))
              surface.name: surface.tokens,
          }),
        );
        return 0;
    }
    return await _audit(found, setting);
  } on OutOfTime catch (stop) {
    stderr.writeln(
      'Read ${stop.done} of ${stop.all} files, and kept what they say.'
      ' Run the same command again: it reads on from there.',
    );
    return kExitAgain;
  } on FormatException catch (error) {
    stderr.writeln('${error.message}\n${parser.usage}');
    return 64;
  }
}
