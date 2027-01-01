/// The browser demo's relay: the board over cards kept in this browser. It
/// answers the request kinds the board and card sheet send, with the card
/// states and offered actions of the server (`board/status.py`,
/// `board/actions.py`).
library;

import 'dart:async';
import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/site/site_flow.dart';
import 'package:todo_implementer/site/site_sample.dart';
import 'package:todo_implementer/sync/board_relay.dart';

export 'package:todo_implementer/site/step_view.dart';

/// Where the board is kept.
const kSiteKey = 'todoimpl.site.board';

/// The demo's board.
class SiteRelay implements BoardRelay {
  SiteRelay._(this._prefs, this._now, this.notes);

  /// Reads the kept board, or seeds the sample on a first (or broken) one.
  static Future<SiteRelay> open({DateTime Function()? now}) async {
    final clock = now ?? DateTime.now;
    final prefs = await SharedPreferences.getInstance();
    List<SiteNote>? kept;
    try {
      if (prefs.getString(kSiteKey) case final text?) {
        if (jsonDecode(text) case final List<dynamic> list) {
          kept = [...list.whereType<Json>().map(SiteNote.fromJson)];
        }
      }
    } on FormatException {
      kept = null;
    }
    return SiteRelay._(prefs, clock, kept ?? sampleNotes(clock()));
  }

  final SharedPreferences _prefs;
  final DateTime Function() _now;

  /// Every card.
  List<SiteNote> notes;

  final StreamController<Board> _boards = StreamController.broadcast();

  /// The card with [id], null when it is gone.
  SiteNote? note(String id) => notes.where((n) => n.id == id).firstOrNull;

  int get _seconds => _now().millisecondsSinceEpoch ~/ 1000;

  /// Keeps and republishes after a change to [n].
  Future<void> changed([SiteNote? n]) async {
    n?.updated = _seconds;
    await _prefs.setString(
      kSiteKey,
      jsonEncode([for (final n in notes) n.toJson()]),
    );
    _boards.add(board);
  }

  /// Brings the sample back, dropping what was entered.
  Future<void> reset() async {
    notes = sampleNotes(_now());
    await changed();
  }

  /// The board as the server would send it.
  Board get board => Board.fromJson({
    'build': 'site',
    'columns': [
      for (final id in columnIds)
        {
          'id': id,
          'label': id,
          'count': notes.where((n) => columnOf(n.stage) == id).length,
        },
    ],
    'repos': {
      for (final n in notes) ...[?n.repo, ...n.repos],
    }.toList()..sort(),
    'tasks': notes.map(cardJson).toList(),
  });

  @override
  Future<Board?> fresh() async => null; // the demo has no PC to ask

  @override
  Stream<Board> boards() {
    late final StreamController<Board> out;
    StreamSubscription<Board>? sub;
    out = StreamController<Board>(
      onListen: () {
        out.add(board);
        sub = _boards.stream.listen(out.add);
      },
      onCancel: () => sub?.cancel(),
    );
    return out.stream;
  }

  @override
  Stream<List<MergeSuggestion>> merges() => const Stream.empty();

  @override
  Json? cachedDetail(String card) => null;

  @override
  Future<RelayOutcome> send(
    String kind,
    Json body, {
    Duration? timeout,
    String? rid,
  }) async {
    final args = objOr(body, 'args') ?? const <String, dynamic>{};
    if (kind == 'snapshot_refresh') return const RelayOk({});
    if (kind == 'new_task') return await _create(args);
    final n = note(str(body, 'card'));
    if (n == null) {
      return const RelayFailed(code: 'not_found', error: 'no such card');
    }
    switch (kind) {
      case 'task_detail':
        return RelayOk({'card': cardJson(n), 'body': n.body});
      case 'task_start':
        n.restart();
      case 'task_ship' when n.stage == 'ship':
        n.stage = 'shipped';
      case 'task_cancel' || 'task_wont':
        n.stage = 'cancelled';
      case 'task_done_manually':
        n.stage = 'done_manually';
      case 'task_priority':
        n.priority = str(args, 'priority', n.priority);
      default:
        return RelayFailed(code: 'disabled', error: 'not in the demo: $kind');
    }
    await changed(n);
    return const RelayOk({});
  }

  Future<RelayOutcome> _create(Json args) async {
    final title = str(args, 'title').trim();
    if (title.isEmpty) {
      return const RelayFailed(code: 'disabled', error: 'no title');
    }
    final id = 'n${_now().microsecondsSinceEpoch}-${notes.length}';
    notes.add(
      SiteNote(
        id: id,
        title: title,
        body: str(args, 'body'),
        repo: strOr(args, 'repo'),
        repos: strs(args, 'repos'),
        updated: _seconds,
      ),
    );
    await changed();
    return RelayOk({'card': id});
  }
}

/// The column of a card at [stage] (`board/status.py`).
String columnOf(String stage) => switch (stage) {
  'backlog' => 'backlog',
  'spec_wait' || 'failed' => 'needs_you',
  'shipped' || 'cancelled' || 'done_manually' => 'done',
  _ => 'running',
};

String _status(SiteNote n) => switch (n.stage) {
  'backlog' => n.repo == null && n.repos.isEmpty ? 'yours' : 'backlog',
  'spec_wait' || 'failed' => 'needs_you',
  'shipped' => 'done',
  'cancelled' || 'done_manually' => n.stage,
  'ship' => 'shipping',
  _ => 'queued',
};

Json _action(String id, String label, {bool confirm = false}) => {
  'id': id,
  'label': label,
  'enabled': true,
  'confirm': confirm,
};

List<Json> _actions(SiteNote n) {
  final open = columnOf(n.stage) != 'done';
  return [
    if (n.stage == 'backlog') _action('start', 'Start'),
    if (n.stage == 'failed' || n.stage == 'cancelled')
      _action('start', 'Restart'),
    if (n.stage == 'ship') _action('ship', 'Ship', confirm: true),
    if (open && columnOf(n.stage) == 'running')
      _action('cancel', 'Cancel', confirm: true),
    if (n.stage == 'backlog' || columnOf(n.stage) == 'needs_you')
      _action('wont', "Won't do", confirm: true),
    if (open) _action('done-manually', 'Done manually', confirm: true),
    if (open)
      {
        ..._action('priority', 'Priority'),
        'value': n.priority,
        'choices': [
          for (final level in const ['high', 'medium', 'low'])
            {'id': level, 'label': level},
        ],
      },
  ];
}

/// The board card of [n] (`common.schema.json#/$defs/task_card`).
Json cardJson(SiteNote n) => {
  'id': n.id,
  'title': n.title,
  'repo': n.repo,
  if (n.repos.isNotEmpty) 'repos': n.repos,
  'priority': n.priority,
  'status': _status(n),
  'column': columnOf(n.stage),
  'current': n.stage == 'backlog' ? '' : n.stage,
  'cost_usd': 0,
  'updated': n.updated,
  'actions': _actions(n),
  if (n.stage == 'spec_wait')
    'needs': {
      'kind': 'spec_questions',
      'category': 'questions',
      'effort': n.questions.length,
      'text': [for (final q in n.questions) str(q, 'title')].join(', '),
    },
  if (n.stage == 'failed')
    'needs': {
      'kind': 'run_failed',
      'category': 'action',
      'effort': 1,
      'text': n.failure,
    },
};
