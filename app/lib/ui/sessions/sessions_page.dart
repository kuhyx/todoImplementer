/// The sessions page (web `sessions/app.ts`): the live `sessions`
/// node as a grid that never scrolls vertically (overflow pages sideways,
/// R7), the toolbar, and the bulk bar while sessions are selected. Every
/// request goes through the relay's session kinds; a success asks the
/// worker to republish so the change shows at once. "New session" opens
/// the new-session page; a tile opens the session's sheet.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/model/sessions.dart';
import 'package:todo_implementer/model/sessions_view.dart';
import 'package:todo_implementer/shell/place.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/page_address.dart';
import 'package:todo_implementer/sync/sessions_feed.dart';
import 'package:todo_implementer/ui/board/card_top.dart';
import 'package:todo_implementer/ui/board/first_picture.dart';
import 'package:todo_implementer/ui/click_place.dart';
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/pc_input.dart';
import 'package:todo_implementer/ui/sessions/bulk_bar.dart';
import 'package:todo_implementer/ui/sessions/new_session_sheet.dart';
import 'package:todo_implementer/ui/sessions/session_glyphs.dart';
import 'package:todo_implementer/ui/sessions/session_sheet.dart';
import 'package:todo_implementer/ui/sessions/session_tile.dart';
import 'package:todo_implementer/ui/sessions/sessions_toolbar.dart';
import 'package:todo_implementer/ui/shade.dart';

/// Sessions page fed by [feed]; requests go through [relay].
class SessionsPage extends StatefulWidget {
  /// Creates the page; [clock] is for tests.
  const new({
    required this.feed,
    required this.relay,
    this.clock = DateTime.now,
    this.queued,
    this.jump,
    this.known,
    super.key,
  });

  /// A session to open (a board session card's tap): the page opens its
  /// sheet once its list has the session or [known] does, then clears it.
  final ValueNotifier<String?>? jump;

  /// What the board knows of a session the list does not have (yet); null
  /// when it knows nothing.
  final Session? Function(String id)? known;

  /// The outbox as it is now (unsent prompts and new sessions); null when
  /// the relay keeps none.
  final List<Json> Function()? queued;

  /// The `sessions` stream.
  final SessionsFeed feed;

  /// Sends the session kinds.
  final BoardRelay relay;

  /// The time idle ages are measured against.
  final DateTime Function() clock;

  @override
  State<SessionsPage> createState() => _SessionsPageState();
}

class _SessionsPageState extends State<SessionsPage> {
  /// The newest list; the open sheet follows its row through it.
  final _list = ValueNotifier<SessionList?>(null);
  StreamSubscription<SessionList>? _sub;
  bool _shown = true;
  SessionQuery _query = const SessionQuery();
  Set<String> _selected = {};
  LoadSteps? _load;

  /// The wait for the first list.
  final _wait = LoadSteps();
  SessionOutcome? _bulk;
  final List<SessionOutcome> _errors = [];

  /// Whether the newest write was refused or failed: its glyph shows until
  /// a later one goes through (the copy button keeps every error).
  bool _failing = false;

  @override
  void initState() {
    super.initState();
    _sub = _wait.follow(widget.feed()).listen((list) {
      _list.value = list;
      firstPicture.show();
    });
    widget.jump?.addListener(_follow);
    _list.addListener(_follow);
    _follow();
  }

  /// Behind another tab the page takes no new list: each one is a read over
  /// mobile data.
  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final shown = Visibility.of(context);
    if (shown == _shown) return;
    _shown = shown;
    shown ? _sub?.resume() : _sub?.pause();
  }

  /// Opens the session the board asked for, on the list's row or on what the
  /// board knows: the sheet turns to the row once the list has it. After the
  /// frame: the page may be building for the first time.
  void _follow() {
    final id = widget.jump?.value;
    if (id == null) return;
    final row = _list.value?.sessions.where((x) => x.id == id).firstOrNull;
    final found = row ?? widget.known?.call(id);
    if (found == null) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || widget.jump?.value != id) return;
      widget.jump?.value = null;
      _open(found);
    });
  }

  @override
  void dispose() {
    widget.jump?.removeListener(_follow);
    unawaited(_sub?.cancel());
    _list.dispose();
    super.dispose();
  }

  /// Sends a session write kind (send, new, stop, answer); a refusal goes to the
  /// copy-errors list, a success republishes the list.
  Future<SessionOutcome> _call(String kind, Json body) async {
    final out = sessionOutcome(await widget.relay.send(kind, body));
    if (!mounted) return out;
    setState(() {
      if (out.kind case OutcomeKind.refused || OutcomeKind.failed) {
        _errors.add(out);
      }
      if (out.kind != OutcomeKind.queued) _failing = out.kind != OutcomeKind.ok;
    });
    if (out.kind == OutcomeKind.ok) {
      unawaited(
        LoadSteps.aside(() => widget.relay.send('snapshot_refresh', const {})),
      );
    }
    return out;
  }

  Future<SessionOutcome> _perform(
    SessionVerb verb,
    List<String> ids, {
    bool unmark = false,
  }) async {
    final out = sessionOutcome(
      await widget.relay.send(
        verb.kind,
        sessionBody(verb, ids, unmark: unmark),
      ),
    );
    if (!mounted) return out;
    setState(() {
      if (out.kind != OutcomeKind.ok) _errors.add(out);
      if (out.kind != OutcomeKind.queued) _failing = out.kind != OutcomeKind.ok;
    });
    if (out.kind == OutcomeKind.ok && verb != SessionVerb.resume) {
      unawaited(
        LoadSteps.aside(() => widget.relay.send('snapshot_refresh', const {})),
      );
    }
    return out;
  }

  Future<void> _runBulk(
    SessionVerb verb,
    List<String> ids, {
    bool unmark = false,
  }) async {
    final load = LoadSteps();
    setState(() {
      _load = load;
      _bulk = null;
    });
    final out = await load.run(() => _perform(verb, ids, unmark: unmark));
    if (!mounted) return;
    setState(() {
      _load = null;
      _bulk = out;
      if (out.kind == OutcomeKind.ok && verb != SessionVerb.resume) {
        _selected = {};
      }
    });
  }

  void _toggle(String id) => setState(() {
    _selected = _selected.contains(id)
        ? ({..._selected}..remove(id))
        : {..._selected, id};
  });

  void _open(Session s) => showModalBottomSheet<void>(
    context: context,
    showDragHandle: false, // the theme draws one, CardTop draws its own
    routeSettings: RouteSettings(name: sessionAddress(s.id)),
    isScrollControlled: true,
    // full screen, not Material 3's 640 dp wide sheet: all the room goes to
    // the session (kuhy, 2026-12-16)
    useSafeArea: true,
    constraints: const BoxConstraints(),
    builder: (sheet) => ClickPlace.open(
      s.shownTitle,
      child: CardTop(
        child: SessionSheet(
          key: ValueKey('sheet-${s.id}'),
          session: s,
          lists: _list,
          perform: _perform,
          call: _call,
          read: widget.relay.send,
          queued: widget.queued,
          onOpen: (id) {
            final next = _list.value?.sessions.where((x) => x.id == id);
            if (next == null || next.isEmpty) return;
            Navigator.of(sheet).pop();
            _open(next.first);
          },
        ),
      ),
    ),
  );

  Future<void> _new() => Navigator.of(context).push(
    MaterialPageRoute<void>(
      fullscreenDialog: true,
      builder: (_) => NewSessionSheet(relay: widget.relay, call: _call),
    ),
  );

  @override
  Widget build(BuildContext context) => ValueListenableBuilder<SessionList?>(
    valueListenable: _list,
    builder: (context, list, _) {
      if (list == null) {
        return Center(child: LoadProgress(_wait, spoken: 'sessions'));
      }
      final now = widget.clock();
      final items = visibleSessions(list.sessions, _query, now);
      final listed = {for (final s in list.sessions) s.id};
      final ids = [
        for (final s in items)
          if (_selected.contains(s.id) && listed.contains(s.id)) s.id,
      ];
      final showBulk = ids.isNotEmpty || _bulk != null;
      place.holds(
        'sessions',
        showBulk || _load != null || _errors.isNotEmpty || !_query.isEmpty,
      );
      return Padding(
        padding: const EdgeInsets.symmetric(horizontal: AppSpacing.sm),
        child: Column(
          children: [
            SessionsToolbar(
              all: list.sessions,
              query: _query,
              shown: items.length,
              onChanged: (q) => setState(() => _query = q),
              onNew: () => unawaited(_new()),
            ),
            if (_errors.isNotEmpty || _unsentNew() > 0) _errorRow(),
            if (_load case final load?) LoadProgress(load),
            if (showBulk)
              BulkBar(
                ids: ids,
                commands: [
                  for (final s in items)
                    if (ids.contains(s.id)) s.resumeCommand,
                ].join('\n'),
                load: _load,
                moveBlock: _moveBlock(items, ids),
                outcome: _bulk,
                onRun: (verb, {unmark = false}) =>
                    unawaited(_runBulk(verb, ids, unmark: unmark)),
                onSelectAll: () => setState(() {
                  final all = {for (final s in items) s.id};
                  _selected = _selected.containsAll(all) ? {} : all;
                }),
                onClear: () => setState(() {
                  _selected = {};
                  _bulk = null;
                }),
              ),
            const SizedBox(height: AppSpacing.xs),
            Expanded(
              child: items.isEmpty
                  ? Center(
                      child: Icon(
                        Icons.terminal,
                        key: const Key('sessions-empty'),
                        size: AppSpacing.xxl * 2,
                        color: context.shade(AppPalette.lineDark),
                      ),
                    )
                  : MousePager(
                      child: FitGrid(
                        key: const Key('sessions-grid'),
                        itemCount: items.length,
                        columns: MediaQuery.sizeOf(context).width < 600 ? 2 : 4,
                        minSquare: 0.55,
                        itemBuilder: (_, i) => ClickPlace.card(
                          items[i].shownTitle,
                          child: SessionTile(
                            key: ValueKey('session-${items[i].id}'),
                            session: items[i],
                            age: ageLabel(items[i], now),
                            selected: _selected.contains(items[i].id),
                            onOpen: () => _open(items[i]),
                            onSelect: () => _toggle(items[i].id),
                          ),
                        ),
                      ),
                    ),
            ),
          ],
        ),
      );
    },
  );

  /// The server's reason the first selected session cannot move, if any.
  String? _moveBlock(List<Session> items, List<String> ids) {
    for (final s in items) {
      if (ids.contains(s.id) && !s.movable) return s.moveReason;
    }
    return null;
  }

  /// New sessions still waiting in the outbox.
  int _unsentNew() => [
    for (final q in widget.queued?.call() ?? const <Json>[])
      if (q['kind'] == kSessionNew) q,
  ].length;

  Widget _errorRow() {
    final last = _failing ? _errors.lastOrNull : null;
    final unsent = _unsentNew();
    return Row(
      children: [
        if (unsent > 0)
          Badge.count(
            key: const Key('sessions-unsent'),
            count: unsent,
            child: Icon(
              Icons.cloud_upload_outlined,
              color: context.shade(AppPalette.mutedOnDark),
              semanticLabel: spoken['unsent'],
            ),
          ),
        if (last != null)
          outcomeGlyph(last, key: const Key('sessions-failure')),
        if (_errors.isNotEmpty)
          Semantics(
            label: spoken['errors'],
            button: true,
            excludeSemantics: true,
            child: IconButton(
              key: const Key('sessions-copy-errors'),
              tooltip: 'errors',
              onPressed: () => Clipboard.setData(
                ClipboardData(text: _errors.map((e) => e.summary).join('\n')),
              ),
              icon: Badge.count(
                count: _errors.length,
                child: const Icon(Icons.copy_all),
              ),
            ),
          ),
      ],
    );
  }
}
