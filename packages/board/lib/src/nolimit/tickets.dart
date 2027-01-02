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

/// The tests that [step] names as failed, each once.
List<String> failuresOf(Step step) {
  final said = step.named.isEmpty ? step.tail : '${step.named}\n${step.tail}';
  return {
    for (final pattern in _failed)
      for (final hit in pattern.allMatches(said)) hit.group(1)!,
  }.toList();
}

String _signatureOf(Step step, String? failure) {
  if (failure == null) return '$_prefix${step.name}';
  final sum = '${sha1.convert(utf8.encode(failure))}'.substring(0, 8);
  return '$_prefix${step.name}-$sum';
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

  /// The file of the report.
  String get path => '${stateRoot(trees.env)}/app-errors/nolimit.json';

  List<_Record> _load() => switch (readJson(path)) {
    {'errors': final List<Object?> errors} => errors.cast<_Record>().toList(),
    _ => [],
  };

  void _save(List<_Record> errors) {
    final report = {'version': 1, 'errors': errors};
    writeText(path, '${pythonJsonEncode(report, indent: 2)}\n');
  }

  /// Counts one sighting of each failure of [step] in [repo].
  Future<void> red(Checkout repo, Step step, DateTime now) => trees.exclusive(
    () async {
      final errors = _load();
      final failures = failuresOf(step);
      final at = _textOf(now);
      final tail = step.tail.runes.toList();
      final end = tail.skip(tail.length > _detail ? tail.length - _detail : 0);
      final named = step.named.isEmpty
          ? ''
          : '${cut(step.named, _detail)}\n...\n';
      final detail =
          'exit ${step.code ?? 'None'} after '
          '${pythonGeneral(step.seconds)} s: ${step.command}\n'
          '$named${String.fromCharCodes(end)}';
      for (final failure in failures.isEmpty ? [null] : failures) {
        final what = failure ?? '`${step.command}`';
        final record = _recordOf(errors, repo, _signatureOf(step, failure), {
          'message':
              'the no-limit runner found $what red (${step.name}): '
              'make it green',
          'first_seen': at,
        });
        record.addAll({
          'count': (record['count']! as num).toInt() + 1,
          'last_seen': at,
          'detail': detail,
          'open': true,
        });
      }
      _save(errors);
    },
  );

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
      ...{'kind': 'nolimit.red', 'count': 0, 'build': 0},
      ...first,
    };
    errors.add(record);
    return record;
  }

  /// Closes each open record of [repo]: its tests are green.
  Future<void> resolve(Checkout repo) => trees.exclusive(() async {
    final errors = _load();
    final app = _appOf(repo);
    final open = [
      for (final error in errors)
        if (error['app'] == app && error['open'] != false) error,
    ];
    for (final error in open) {
      error['open'] = false;
    }
    if (open.isNotEmpty) _save(errors);
  });
}
