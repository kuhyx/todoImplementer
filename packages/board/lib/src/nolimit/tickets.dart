/// A red step becomes tickets in the loop of the errors, one per failure.
/// Python: `nolimit/tickets.py`.
library;

import 'dart:convert';

import 'package:board/src/files.dart';
import 'package:board/src/nolimit/checkouts.dart';
import 'package:board/src/nolimit/steps.dart';
import 'package:board/src/nolimit/worktree.dart';
import 'package:board/src/places.dart';
import 'package:board/src/text.dart';
import 'package:crypto/crypto.dart';
import 'package:python_compat/python_compat.dart';

const String _prefix = 'nolimit-';
const int _detail = 1500;
const String _redFile = 'nolimit.json';
const String _slowFile = 'slow-steps.json';
final List<RegExp> _failed = [
  // pytest's short summary.
  pythonRegExp(r'^FAILED (\S+)', multiLine: true),
  // A red setup, or a file that pytest cannot import.
  pythonRegExp(r'^ERROR (\S+\.py(?:::\S+)?)(?= |$)', multiLine: true),
  // vitest; only a test file, for pytest-cov has a FAIL line of its own.
  pythonRegExp(
    r'^\s*FAIL\s+(\S+\.(?:test|spec)\.[cm]?[jt]sx?)\b',
    multiLine: true,
  ),
];

typedef _Record = Map<String, Object?>;
typedef _Sighting = ({String signature, String message, String detail});

/// The tests that [step] names as failed, each once.
List<String> failuresOf(Step step) {
  final said = step.named.isEmpty ? step.tail : '${step.named}\n${step.tail}';
  return {
    for (final pattern in _failed)
      for (final hit in pattern.allMatches(said)) hit.group(1)!,
  }.toList();
}

String _sumOf(String text) =>
    '${sha1.convert(utf8.encode(text))}'.substring(0, 8);

String _linesOf(Object? missed) => switch (missed) {
  null || '' => '-',
  _ => '$missed',
};

String _signatureOf(Step step, String? failure) {
  if (failure == null) return '$_prefix${step.name}';
  return '$_prefix${step.name}-${_sumOf(failure)}';
}

String _appOf(Checkout repo) {
  final name = repo.name
      .toLowerCase()
      .replaceAll(RegExp('[^a-z0-9_-]+'), '-')
      .replaceAll(RegExp(r'^-+|-+$'), '');
  return name.isEmpty ? 'repo' : name;
}

String _textOf(DateTime time) =>
    '${time.toUtc().toIso8601String().substring(0, 19)}+00:00';

/// The report of the night, which the loop of the errors reads.
class Tickets {
  /// Below the error state that the environment names; [trees] has the lock.
  const new(this.trees);

  /// The worktrees of the night.
  final Worktrees trees;

  String _pathOf(String file) => '${stateRoot(trees.env)}/app-errors/$file';

  List<_Record> _load(String file) => switch (readJson(_pathOf(file))) {
    {'errors': final List<Object?> errors} => errors.cast<_Record>().toList(),
    _ => [],
  };

  void _save(String file, List<_Record> errors) {
    final report = {'version': 1, 'errors': errors};
    writeText(_pathOf(file), '${pythonJsonEncode(report, indent: 2)}\n');
  }

  /// Counts one sighting of each failure of [step] in [repo].
  Future<void> red(Checkout repo, Step step, DateTime now) {
    final failures = failuresOf(step);
    final tail = step.tail.runes.toList();
    final end = tail.skip(tail.length > _detail ? tail.length - _detail : 0);
    final named = step.named.isEmpty
        ? ''
        : '${cut(step.named, _detail)}\n...\n';
    return _count(repo, now, [
      for (final failure in failures.isEmpty ? [null] : failures)
        (
          signature: _signatureOf(step, failure),
          message:
              'the no-limit runner found ${failure ?? '`${step.command}`'} '
              'red (${step.name}): make it green',
          detail:
              'exit ${step.code ?? 'None'} after '
              '${pythonGeneral(step.seconds)} s: ${step.command}\n'
              '$named${String.fromCharCodes(end)}',
        ),
    ]);
  }

  /// Counts one sighting of each file of [files], which `coverage-gaps --json`
  /// gave for [repo].
  Future<void> gaps(
    Checkout repo,
    List<Map<String, Object?>> files,
    DateTime now,
  ) => _count(repo, now, [
    for (final file in files)
      (
        signature: '${_prefix}coverage-${_sumOf('${file['path']}')}',
        message:
            'the no-limit runner found ${file['path']} not fully covered '
            '(lines ${_linesOf(file['missed_lines'])}, '
            '${file['missed_branch_count'] ?? 0} branches): cover it',
        detail: cut(pythonJsonEncode(file), _detail),
      ),
  ]);

  /// Counts one sighting of a step that the limit of a minute cut: the same
  /// ticket as the slow step of a card (Python: `errors/slowstep.py`).
  Future<void> slow(Checkout repo, Step step, DateTime now) => _count(
    repo,
    now,
    [
      (
        signature: 'slow-$_prefix${step.name}',
        message:
            'a gate step ran over 60 s with no activity '
            '($_prefix${step.name}); make it finish under 60 s',
        detail: 'no-limit step cut at 60 s: ${step.command}',
      ),
    ],
    file: _slowFile,
    kind: 'perf.slowstep',
  );

  Future<void> _count(
    Checkout repo,
    DateTime now,
    List<_Sighting> seen, {
    String file = _redFile,
    String kind = 'nolimit.red',
  }) => trees.exclusive(() async {
    if (seen.isEmpty) return;
    final errors = _load(file);
    final at = _textOf(now);
    for (final (:signature, :message, :detail) in seen) {
      final record = _recordOf(errors, repo, signature, {
        'kind': kind,
        'count': 0,
        'build': 0,
        'message': message,
        'first_seen': at,
      });
      record.addAll({
        'count': (record['count']! as num).toInt() + 1,
        'last_seen': at,
        'detail': detail,
        'open': true,
      });
    }
    _save(file, errors);
  });

  /// The record of [signature]; a new one starts with [first].
  _Record _recordOf(
    List<_Record> errors,
    Checkout repo,
    String signature,
    _Record first,
  ) {
    final app = _appOf(repo);
    for (final error in errors) {
      if (error['app'] == app && error['signature'] == signature) return error;
    }
    final record = <String, Object?>{
      ...{'app': app, 'repo': repo.slug, 'signature': signature},
      ...first,
    };
    errors.add(record);
    return record;
  }

  /// Closes each open record of [repo] from before [now]: its tests are green.
  /// What the visit of [now] itself found, as a bad bump, stays open.
  Future<void> resolve(Checkout repo, DateTime now) =>
      trees.exclusive(() async {
        final errors = _load(_redFile);
        final app = _appOf(repo);
        final at = _textOf(now);
        final open = [
          for (final error in errors)
            if (error['app'] == app && error['open'] != false)
              if (error['last_seen'] != at) error,
        ];
        for (final error in open) {
          error['open'] = false;
        }
        if (open.isNotEmpty) _save(_redFile, errors);
      });
}
