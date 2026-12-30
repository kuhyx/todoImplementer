/// The `sessions` node: exactly the `GET /api/sessions` body
/// (`contracts/sessions.schema.json`). Status, done, group and the resume
/// command come from the server; the app only filters, sorts and draws.
library;

import 'package:flutter/foundation.dart';
import 'package:todo_implementer/model/board.dart' show BoardSession;
import 'package:todo_implementer/model/json.dart';

/// A session's status tag (`$defs/status`), in the server's group order.
enum SessionStatus {
  /// The last reply ended on `A:`.
  needsAction,

  /// The last reply ended on `Q:`.
  question,

  /// The last reply carried no tag.
  untagged,

  /// The last reply ended on `R:`.
  running,

  /// The last reply ended on `D:`.
  done,

  /// The last reply ended on `C:` (continued in a new session).
  continuing,

  /// Its claude is closed and its last turn never finished.
  abandoned;

  /// The wire spelling.
  String get wire => this == needsAction ? 'needs_action' : name;

  /// Parses [s]; an unknown tag reads as [untagged].
  static SessionStatus of(String s) =>
      values.firstWhere((v) => v.wire == s, orElse: () => untagged);
}

/// How a row stands (`mark`): done by hand, by its own tag, or open.
enum SessionMark {
  /// Marked done by hand (the only mark the app can undo).
  manual,

  /// Done by its own status tag.
  tag,

  /// Not done.
  open;

  /// Parses [s]; an unknown mark reads as [open].
  static SessionMark of(String s) =>
      values.firstWhere((v) => v.name == s, orElse: () => open);

  /// Sort rank: hand marks first, then tags, then open (web `markRank`).
  int get rank => switch (this) {
    manual => 0,
    tag => 1,
    open => 2,
  };
}

/// One session (`$defs/session`).
@immutable
class Session {
  /// Creates a session.
  const new({
    required this.id,
    required this.cwd,
    required this.project,
    required this.title,
    required this.status,
    required this.done,
    required this.group,
    required this.mark,
    required this.resumeCommand,
    this.movable = false,
    this.moveReason = '',
    this.lastTs,
    this.lastUser = '',
    this.lastAssistant = '',
    this.name = '',
    this.continues,
    this.continuedBy,
    this.model,
    this.device,
    this.sendOk = false,
    this.sendReason = '',
    this.stopOk = false,
    this.turn,
    this.waiting = false,
    this.asking,
  });

  /// Parses a session.
  factory fromJson(Json j) => Session(
    id: str(j, 'id'),
    cwd: str(j, 'cwd'),
    project: str(j, 'project'),
    title: str(j, 'title'),
    status: SessionStatus.of(str(j, 'status')),
    done: flag(j, 'done'),
    group: intOr(j, 'group') ?? 2,
    mark: SessionMark.of(str(j, 'mark', 'open')),
    resumeCommand: str(j, 'resume_command'),
    movable: flag(j, 'movable'),
    moveReason: str(j, 'move_reason'),
    lastTs: DateTime.tryParse(str(j, 'last_ts')),
    lastUser: str(j, 'last_user'),
    lastAssistant: str(j, 'last_assistant'),
    name: str(j, 'name'),
    continues: _ref(objOr(j, 'continues')),
    continuedBy: _ref(objOr(j, 'continued_by')),
    model: strOr(j, 'model'),
    device: strOr(j, 'device'),
    sendOk: flag(j, 'send_ok'),
    sendReason: str(j, 'send_reason'),
    stopOk: flag(j, 'stop_ok'),
    turn: switch (objOr(j, 'turn')) {
      final t? => SessionTurn.fromJson(t),
      null => null,
    },
    waiting: flag(j, 'waiting'),
    asking: switch (objOr(j, 'asking')) {
      final a? => (
        id: str(a, 'id'),
        command: str(a, 'command'),
        reason: str(a, 'reason'),
      ),
      null => null,
    },
  );

  /// What the board knows of [card]: its sheet opens on this until the list
  /// has the session (1d81e680-0: a list behind the board opened nothing).
  factory ofBoard(BoardSession card) => Session(
    id: card.id,
    cwd: card.cwd,
    project: card.project,
    title: card.title,
    status: switch (card.kind) {
      'working' => SessionStatus.running,
      'needs' => SessionStatus.needsAction,
      'done' => SessionStatus.done,
      _ => SessionStatus.untagged,
    },
    done: card.kind == 'done',
    group: card.kind == 'done' ? 4 : 0,
    mark: card.kind == 'done' ? SessionMark.tag : SessionMark.open,
    resumeCommand: card.resumeCommand,
    moveReason: 'the list of sessions does not have it yet',
    lastTs: switch (card.updated) {
      final at? => DateTime.fromMillisecondsSinceEpoch(at * 1000),
      null => null,
    },
    lastAssistant: card.current,
    model: card.model,
    device: card.device,
    sendOk: card.sendReason == null,
    sendReason: card.sendReason ?? '',
  );

  static SessionRef? _ref(Json? j) =>
      j == null ? null : (id: str(j, 'id'), title: str(j, 'title'));

  /// Canonical session uuid.
  final String id;

  /// Working directory of the transcript.
  final String cwd;

  /// Basename of [cwd] (`~` for home).
  final String project;

  /// The session's title (kuhy's content).
  final String title;

  /// Status tag of the last reply.
  final SessionStatus status;

  /// Done by tag or by hand.
  final bool done;

  /// The server's urgency group, 0 (needs action) to 4 (done).
  final int group;

  /// How the row stands.
  final SessionMark mark;

  /// `cd '<cwd>' && claude --resume <id>`.
  final String resumeCommand;

  /// The server says it can move to the board (never computed here).
  final bool movable;

  /// Why it cannot move ('' when it can): the disabled button's label.
  final String moveReason;

  /// Time of the newest prompt or reply, if the transcript had one.
  final DateTime? lastTs;

  /// The last prompt (cut to 400 characters by the server).
  final String lastUser;

  /// The end of the last reply (its last 600 characters).
  final String lastAssistant;

  /// Claude Code's own title (`cont-auto-<id>` for a continuation): the
  /// details line.
  final String name;

  /// The session a `cont-auto-<id>` one continues (its shown title).
  final SessionRef? continues;

  /// The session that went on from this `continuing` one: the sheet's link.
  final SessionRef? continuedBy;

  /// The model of the last reply: the read-only chip (a send runs on it).
  final String? model;

  /// The other device it is on ("laptop kuchynet", "phone"); null: this PC.
  final String? device;

  /// The server says a send would start a turn now (never computed here).
  final bool sendOk;

  /// Why send is refused ('' when it is not): the disabled button's tooltip.
  final String sendReason;

  /// A phone or page turn runs in it now: stop is offered instead of send.
  final bool stopOk;

  /// The last turn a phone or the page sent to it; null for the others.
  final SessionTurn? turn;

  /// A phone or page turn ended and kuhy has not looked yet.
  final bool waiting;

  /// The prompt its claude waits at in a board pane: Allow and Deny.
  final SessionAsking? asking;

  /// A phone or page turn runs in it.
  bool get turnRuns => stopOk || turn?.state == TurnState.running;

  /// A turn runs in it, the phone's or its own claude's (busy in a terminal
  /// or a board pane, where a send is typed in): the sheet reads on.
  bool get works => turnRuns || status == SessionStatus.running;

  /// Its last phone or page turn failed (the reason is [SessionTurn.reason]).
  bool get turnFailed => turn?.state == TurnState.failed;

  /// The title, or the id's first block for an untitled session.
  String get shownTitle => title.isEmpty ? id.split('-').first : title;
}

/// Another session named by id and shown title (`$defs/session_ref`).
typedef SessionRef = ({String id, String title});

/// A permission prompt of Claude Code's own: its id (an answer names it, so
/// a late tap allows nothing else), the command, and why it asks.
typedef SessionAsking = ({String id, String command, String reason});

/// How the last phone or page turn stands (`$defs/turn` `state`).
enum TurnState {
  /// Its unit runs.
  running,

  /// It finished well.
  ended,

  /// It ended in an error.
  failed,

  /// Kuhy pressed stop.
  stopped;

  /// Parses [s]; an unknown state reads as [ended].
  static TurnState of(String s) =>
      values.firstWhere((v) => v.name == s, orElse: () => ended);
}

/// The last turn a phone or the page sent (`$defs/turn`).
@immutable
class SessionTurn {
  /// Creates the turn.
  const new({required this.state, this.reason = '', this.origin = 'phone'});

  /// Parses it.
  factory fromJson(Json j) => SessionTurn(
    state: TurnState.of(str(j, 'state')),
    reason: str(j, 'reason'),
    origin: str(j, 'origin', 'phone'),
  );

  /// How it stands.
  final TurnState state;

  /// Why it failed ('' otherwise): the failure glyph's tooltip.
  final String reason;

  /// `phone` or `web`.
  final String origin;
}

/// The whole node (`$defs/list`).
@immutable
class SessionList {
  /// Creates the list.
  const new({required this.sessions, this.scanned = 0});

  /// Parses the node; RTDB drops an empty list, so a missing one is empty.
  factory fromJson(Json j) => SessionList(
    sessions: objs(j, 'sessions').map(_row).toList(),
    scanned: intOr(j, 'scanned') ?? 0,
  );

  static final Session Function(Json) _row = perRow(Session.fromJson);

  /// Sessions in the server's order (urgency group, newest first).
  final List<Session> sessions;

  /// Transcript files the server examined.
  final int scanned;
}
