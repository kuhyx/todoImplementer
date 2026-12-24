/// A task's free-model issue log (`GET /api/task/<id>/issues`, ndjson), with
/// the page's filters, search and sort.
library;

import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:fuzzy_search/fuzzy_search.dart';
import 'package:todo_implementer/model/json.dart';

/// `raw` is a line that is not an issue record.
enum IssueState {
  /// Not fixed.
  open,

  /// Fixed by the manager.
  fixed,

  /// A line that is not an issue record.
  raw,
}

/// One line of the log.
@immutable
class Issue {
  /// Creates an issue.
  const new({
    required this.line,
    required this.state,
    required this.symptom,
    this.ts,
    this.child = '',
    this.phase = '',
    this.model = '',
    this.action = '',
  });

  /// Parses line number [line]; anything but a record is kept as raw text.
  factory parse(int line, String text) {
    Object? found;
    try {
      found = jsonDecode(text);
    } on FormatException {
      found = null;
    }
    if (found case {
      'child': final String child,
      'phase': final String phase,
      'symptom': final String symptom,
      'ts': final num ts,
    }) {
      final record = found as Json;
      return Issue(
        line: line,
        state: flag(record, 'fixed') ? IssueState.fixed : IssueState.open,
        symptom: symptom,
        ts: ts,
        child: child,
        phase: phase,
        model: strOr(record, 'model') ?? '',
        action: strOr(record, 'action') ?? '',
      );
    }
    return Issue(line: line, state: IssueState.raw, symptom: text);
  }

  /// Line number in the log, 1-based: the row's id.
  final int line;

  /// Open, fixed or raw.
  final IssueState state;

  /// What went wrong; the whole line of a raw row.
  final String symptom;

  /// Epoch seconds; null for a raw row.
  final num? ts;

  /// The child's repo.
  final String child;

  /// The phase it happened in.
  final String phase;

  /// The free model, empty when none was named.
  final String model;

  /// What the manager did.
  final String action;

  /// The value of a filter or sort [key].
  String field(IssueKey key) => switch (key) {
    IssueKey.repo => child,
    IssueKey.phase => phase,
    IssueKey.model => model,
  };
}

/// The filters that pick one of the log's own values.
enum IssueKey {
  /// The child's repo.
  repo,

  /// The phase.
  phase,

  /// The model.
  model,
}

/// Every non-blank line of the log, in file order.
List<Issue> parseLog(String text) => [
  for (final (i, raw) in text.split('\n').indexed)
    if (raw.trim().isNotEmpty) Issue.parse(i + 1, raw),
];

/// What the page shows.
@immutable
class IssueQuery {
  /// Creates a query; the default shows everything, newest first.
  const new({
    this.state,
    this.picks = const {},
    this.search = '',
    this.oldest = false,
  });

  /// Only this state; null shows all.
  final IssueState? state;

  /// The value picked per filter.
  final Map<IssueKey, String> picks;

  /// Words the shown rows hold; the closest rows show if none holds them.
  final String search;

  /// Oldest first.
  final bool oldest;

  /// This query with the given fields changed; [state] is taken as it is.
  IssueQuery withState(IssueState? state) =>
      IssueQuery(state: state, picks: picks, search: search, oldest: oldest);

  /// This query with [key] set to [value], or cleared (null).
  IssueQuery pick(IssueKey key, String? value) => IssueQuery(
    state: state,
    picks: {
      for (final e in picks.entries)
        if (e.key != key) e.key: e.value,
      key: ?value,
    },
    search: search,
    oldest: oldest,
  );

  /// This query with other search words.
  IssueQuery find(String search) =>
      IssueQuery(state: state, picks: picks, search: search, oldest: oldest);

  /// This query in the other order.
  IssueQuery flip() =>
      IssueQuery(state: state, picks: picks, search: search, oldest: !oldest);

  bool _has(Issue i) {
    if (state != null && i.state != state) return false;
    return picks.entries.every((p) => i.field(p.key) == p.value);
  }

  /// The rows to show. A raw row has no time and goes by its line.
  List<Issue> apply(List<Issue> issues) {
    final kept =
        fuzzyFilter(
          search,
          issues.where(_has),
          (i) => [i.child, i.phase, i.model, i.symptom, i.action],
        )..sort((a, b) {
          final byTime = (b.ts ?? double.negativeInfinity).compareTo(
            a.ts ?? double.negativeInfinity,
          );
          return byTime != 0 ? byTime : b.line - a.line;
        });
    return oldest ? kept.reversed.toList() : kept;
  }
}

/// How often each value of [key] occurs, most frequent first; empty values
/// are left out.
List<(String, int)> tally(List<Issue> issues, IssueKey key) {
  final counts = <String, int>{};
  for (final i in issues) {
    final value = i.field(key);
    if (value.isNotEmpty) counts[value] = (counts[value] ?? 0) + 1;
  }
  return [for (final e in counts.entries) (e.key, e.value)]..sort((a, b) {
    final byCount = b.$2 - a.$2;
    return byCount != 0 ? byCount : a.$1.compareTo(b.$1);
  });
}
