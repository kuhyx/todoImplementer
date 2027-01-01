/// The `board` node: exactly the `GET /api/board` body
/// (`contracts/board.schema.json`). Status, columns and the offered actions
/// are computed on the server; the app never recomputes them.
library;

import 'package:flutter/foundation.dart';
import 'package:todo_implementer/model/card_parts.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/model/repo_part.dart';
import 'package:todo_implementer/model/run_override.dart';

export 'package:todo_implementer/model/card_parts.dart';
export 'package:todo_implementer/model/repo_part.dart';

/// The four board columns, in board order (Finished went, 2026-12-15: a
/// session that says it is done waits in Needs you for kuhy's Done).
const columnIds = ['backlog', 'running', 'needs_you', 'done'];

/// A tile's start in epoch seconds; null when the PC does not know it.
double? startedOf(Json j) => j['started'] is num ? numOf(j, 'started') : null;

/// One board card (`common.schema.json#/$defs/task_card`).
@immutable
class TaskCard {
  /// Creates a card.
  const new({
    required this.id,
    required this.title,
    required this.repo,
    required this.priority,
    required this.status,
    required this.column,
    required this.current,
    required this.costUsd,
    required this.actions,
    this.stage,
    this.needs,
    this.route,
    this.updated,
    this.started,
    this.cheap = false,
    this.free = false,
    this.escalated = false,
    this.images = const [],
    this.parts = const [],
    this.lane = 'kuhy',
    this.umbrella,
    this.suggested = false,
    this.yourSteps,
    this.short,
    this.repos = const [],
    this.step,
  });

  /// Parses a card.
  factory fromJson(Json j) {
    final needs = objOr(j, 'needs');
    final tier = objOr(j, 'tier') ?? const <String, dynamic>{};
    return TaskCard(
      id: str(j, 'id'),
      title: str(j, 'title'),
      short: strOr(j, 'short'),
      repo: strOr(j, 'repo'),
      repos: strs(j, 'repos'),
      priority: str(j, 'priority'),
      status: str(j, 'status'),
      column: str(j, 'column'),
      current: str(j, 'current'),
      costUsd: numOf(j, 'cost_usd'),
      actions: objs(j, 'actions').map(CardAction.fromJson).toList(),
      stage: strOr(j, 'stage'),
      needs: needs == null ? null : Needs.fromJson(needs),
      route: strOr(j, 'route'),
      updated: intOr(j, 'updated'),
      started: startedOf(j),
      step: stepOf(j),
      cheap: flag(tier, 'cheap'),
      free: flag(tier, 'free'),
      escalated: flag(tier, 'escalated'),
      images: objs(j, 'images').map(NoteImage.fromJson).toList(),
      parts: objs(j, 'parts').map(RepoPart.fromJson).toList(),
      lane: strOr(j, 'lane') ?? 'kuhy',
      suggested: flag(j, 'suggested'),
      yourSteps: strOr(j, 'your_steps'),
      umbrella: switch (objOr(j, 'umbrella')) {
        final u? => (
          done: intOr(u, 'done') ?? 0,
          total: intOr(u, 'total') ?? 0,
        ),
        null => null,
      },
    );
  }

  /// Who asked for the work the run starts with: `kuhy`, `board` or `app`
  /// (other apps' error reports); Backlog puts kuhy's first (T2580).
  final String lane;

  /// The Activity app suggested it or a part of it.
  final bool suggested;

  /// The open steps of a manual card without parts, as [RepoPart.yourSteps].
  final String? yourSteps;

  /// Item id.
  final String id;

  /// The note's title (kuhy's own content), in full: the open card has it.
  final String title;

  /// The repos of one task over several ([repo] is null then, 90e6bbdc-0).
  final List<String> repos;

  /// Its short title, at most 8 words (1de3f57c-0); null when [title] is one.
  final String? short;

  /// What its tile says.
  String get name => short ?? title;

  /// What its open sheet says: the full title, but never only the repo's name.
  String get heading =>
      title.toLowerCase() == repo?.split('/').last.toLowerCase() ? name : title;

  /// `owner/name`; null = the note has no repo (Yours).
  final String? repo;

  /// Note priority.
  final String priority;

  /// The single server-computed status.
  final String status;

  /// Column id.
  final String column;

  /// One line on what it does or waits on.
  final String current;

  /// Run cost so far.
  final double costUsd;

  /// Buttons the server offers.
  final List<CardAction> actions;

  /// Run stage; null before a run.
  final String? stage;

  /// Why it needs kuhy; null outside Needs you.
  final Needs? needs;

  /// Latest turn's route: plan, credits or null.
  final String? route;

  /// Last change (epoch s).
  final int? updated;

  /// The start of its run's cycle (epoch s), which no update moves; null
  /// before a run. Its place in Running.
  final double? started;

  /// The step it is on; null outside Running.
  final CardStep? step;

  /// Sonnet manager.
  final bool cheap;

  /// Free models allowed.
  final bool free;

  /// Opus took over.
  final bool escalated;

  /// The todo-images the note links, first-seen order (T2535).
  final List<NoteImage> images;

  /// An umbrella card's children, done and in all; null on any other card.
  final ({int done, int total})? umbrella;

  /// A repo card's parts, in work order; empty on any other card.
  final List<RepoPart> parts;

  /// Open todo notes behind this card's parts. A repo is one card whatever
  /// notes it has, so the todo app lists more rows than the board has cards.
  /// A `held` part is on its older run's own card, a `done` one is closed.
  int get openNotes => {
    for (final p in parts)
      if (p.state != 'held' && p.state != 'done') p.id.split('-').first,
  }.length;
}

/// A column header: id, the server's label (spoken) and its card count.
@immutable
class BoardColumn {
  /// Creates the header.
  const new(this.id, this.label, this.count);

  /// `backlog`, `running`, `needs_you`, `done`.
  final String id;

  /// Spoken label.
  final String label;

  /// Cards in the column (before filters).
  final int count;
}

/// One of kuhy's own Claude Code sessions as a board card
/// (`board.schema.json#/$defs/session_card`, DOCS-term.md "His own
/// sessions"). The server picks its column and kind; tapping it opens the
/// session on the Sessions page.
@immutable
class BoardSession {
  /// Creates a session card.
  const new({
    required this.id,
    required this.column,
    required this.kind,
    required this.title,
    this.short,
    this.current = '',
    this.project = '',
    this.terminal,
    this.device,
    this.file,
    this.updated,
    this.started,
    this.cwd = '',
    this.resumeCommand = '',
    this.model,
    this.sendReason,
    this.step,
  });

  /// Parses one `sessions` entry.
  factory fromJson(Json j) => BoardSession(
    id: str(j, 'id'),
    column: str(j, 'column', 'finished'),
    kind: str(j, 'kind', 'finished'),
    title: str(j, 'title'),
    short: strOr(j, 'short'),
    current: str(j, 'current'),
    project: str(j, 'project'),
    terminal: strOr(j, 'terminal'),
    device: strOr(j, 'device'),
    file: strOr(j, 'file'),
    updated: intOr(j, 'updated'),
    started: startedOf(j),
    cwd: str(j, 'cwd'),
    resumeCommand: str(j, 'resume_command'),
    model: strOr(j, 'model'),
    sendReason: strOr(j, 'send_reason'),
    step: stepOf(j),
  );

  /// The session id (its transcript's uuid).
  final String id;

  /// `running`, `needs_you` or `done`.
  final String column;

  /// `working`, `needs`, `finished` (says it is done) or `done`.
  final String kind;

  /// Its title (kuhy's own words).
  final String title;

  /// Its short title, when [title] is his whole first prompt.
  final String? short;

  /// What its tile says.
  String get name => short ?? title;

  /// What it last said.
  final String current;

  /// The repo or folder it runs in.
  final String project;

  /// Where its claude runs now ("Terminator", "tmux"); null: not running.
  final String? terminal;

  /// The other device it is on ("laptop kuchynet", "phone"); null: this PC.
  final String? device;

  /// The newest file it sent or named that is still on this PC.
  final String? file;

  /// Epoch seconds of its last write.
  final int? updated;

  /// Epoch seconds of its start, a handoff's first session's; its place in
  /// Running.
  final double? started;

  /// The folder it runs in.
  final String cwd;

  /// The line that resumes it in a terminal.
  final String resumeCommand;

  /// The model of its last reply.
  final String? model;

  /// The step it is on; null outside Running.
  final CardStep? step;

  /// Why Send cannot act now; null when it can.
  final String? sendReason;
}

/// The whole board snapshot.
@immutable
class Board {
  /// Creates a board.
  const new({
    required this.build,
    required this.columns,
    required this.repos,
    required this.tasks,
    required this.slotsUsed,
    required this.limitActive,
    required this.creditsEnabled,
    this.sessions = const [],
    this.creditsState = 'off',
    this.credits = const {},
    this.limitUntil,
    this.error,
    this.alert,
    this.apiKeyLevel = 'ok',
    this.apiKeyText,
    this.runOverride,
    this.raw = const {},
  });

  /// Parses the `board` unit.
  factory fromJson(Json j) {
    final limit = objOr(j, 'limit') ?? const <String, dynamic>{};
    final credits = objOr(limit, 'credits') ?? const <String, dynamic>{};
    final key = objOr(j, 'api_key');
    return Board(
      build: str(j, 'build'),
      columns: [
        for (final c in objs(j, 'columns'))
          BoardColumn(str(c, 'id'), str(c, 'label'), intOr(c, 'count') ?? 0),
      ],
      repos: strs(j, 'repos'),
      tasks: objs(j, 'tasks').map(_card).toList(),
      sessions: objs(j, 'sessions').map(_session).toList(),
      slotsUsed: intOr(objOr(j, 'slots') ?? const {}, 'used') ?? 0,
      limitActive: flag(limit, 'active'),
      creditsEnabled: flag(credits, 'enabled'),
      creditsState: str(credits, 'state', 'off'),
      credits: credits,
      limitUntil: intOr(limit, 'until'),
      error: strOr(objOr(j, 'error') ?? const {}, 'message'),
      alert: strOr(objOr(j, 'alert') ?? const {}, 'text'),
      apiKeyLevel: key == null ? 'ok' : str(key, 'level', 'ok'),
      apiKeyText: key == null ? null : strOr(key, 'text'),
      runOverride: switch (objOr(j, 'run_override')) {
        final o? => RunOverride.fromJson(o),
        null => null,
      },
      raw: j,
    );
  }

  /// How many cards and sessions wait for him: the Needs you tab's count
  /// with no filter.
  int get waiting =>
      tasks.where((t) => t.column == 'needs_you').length +
      sessions.where((s) => s.column == 'needs_you').length;

  static final TaskCard Function(Json) _card = perRow(TaskCard.fromJson);
  static final BoardSession Function(Json) _session = perRow(
    BoardSession.fromJson,
  );

  /// The `board` node it was parsed from (kept on disk, T2603).
  final Json raw;

  /// Server build id.
  final String build;

  /// The four columns.
  final List<BoardColumn> columns;

  /// Known repos.
  final List<String> repos;

  /// Every card.
  final List<TaskCard> tasks;

  /// His own open Claude Code sessions, as cards (none on an older server).
  final List<BoardSession> sessions;

  /// Running slots in use.
  final int slotsUsed;

  /// A Claude plan limit is active.
  final bool limitActive;

  /// The temporary default model and effort of every card; null on a board
  /// that predates it (no button).
  final RunOverride? runOverride;

  /// The free API credits fallback setting.
  final bool creditsEnabled;

  /// `off`, `ready`, `exhausted`, `unavailable`.
  final String creditsState;

  /// The `limit.credits` object as sent (cap, spend, over_cap).
  final Json credits;

  /// Epoch seconds the plan limit lifts, while one is active.
  final int? limitUntil;

  /// Board-level error (stale cards); spoken.
  final String? error;

  /// Overage alert; spoken.
  final String? alert;

  /// API key banner level: ok, warn, error.
  final String apiKeyLevel;

  /// API key banner text; spoken.
  final String? apiKeyText;
}
