/// The board page: the live `board` node from the relay, drawn as status
/// strip, toolbar, column tabs and a card grid that never scrolls vertically
/// (overflow pages sideways, R7). Tapping a card opens its sheet.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/board_view.dart';
import 'package:todo_implementer/model/done_now.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/notify/desk_notes.dart';
import 'package:todo_implementer/notify/phone_push.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/page_address.dart';
import 'package:todo_implementer/sync/share_in.dart';
import 'package:todo_implementer/sync/uninstall_backup.dart';
import 'package:todo_implementer/ui/board/backup_banner.dart';
import 'package:todo_implementer/ui/board/board_grid.dart';
import 'package:todo_implementer/ui/board/board_header.dart';
import 'package:todo_implementer/ui/board/card_kinds.dart';
import 'package:todo_implementer/ui/board/card_sheet.dart';
import 'package:todo_implementer/ui/board/first_picture.dart';
import 'package:todo_implementer/ui/board/glyphs.dart';
import 'package:todo_implementer/ui/board/new_task_door.dart';
import 'package:todo_implementer/ui/board/notes_banner.dart';
import 'package:todo_implementer/ui/board/usage_week.dart';
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/shade.dart';

/// The width from which every column shows at once, its tab as its head: half
/// of his screen (1,280 px) has what runs beside what waits for him.
const kAllColumns = 900.0;

/// The least width of a tile beside the other columns.
const _tileWidth = 180;

/// How long a tap on the notification waits for the board as it is now; then
/// the kept one answers it.
const kFreshPatience = Duration(seconds: 10);

/// Board page fed by [relay].
class BoardPage extends StatefulWidget {
  /// Creates the page.
  const new({
    required this.relay,
    this.usage,
    this.planWeeks,
    this.backup,
    this.onSession,
    this.openCard,
    this.needsYou,
    this.shares,
    this.notes,
    this.onGateway,
    this.header,
    super.key,
  });

  /// Opens one of his own sessions on the Sessions page (a session card's
  /// tap); null leaves the tile inert.
  final ValueChanged<String>? onSession;

  /// A card to open once the board is there (the PC page's `#task=<id>`, or a
  /// card or part tapped in Tasks);
  /// the page clears it.
  final ValueNotifier<String?>? openCard;

  /// A tap on the notification: reads the board as it is now, turns to the
  /// Needs you column and, when one card alone waits, opens it.
  final AttentionTap? needsYou;

  /// What other apps share: opens the new task form with it.
  final ShareIn? shares;

  /// The PC page's notifications: a banner asks for them once.
  final DeskNotes? notes;

  /// Opens the gateway panel; null (the phone) shows no button.
  final VoidCallback? onGateway;

  /// Drawn in place of the status strip (the browser demo, which has no PC
  /// to report on).
  final Widget? header;

  /// The link to the PC.
  final BoardRelay relay;

  /// The `usage` node as it changes (the plan ring), if the relay has it.
  final Stream<Json>? usage;

  /// Reads the plan weeks before this one.
  final ReadPlanWeeks? planWeeks;

  /// The uninstall backup behind the banner ([sdcardBackup] when null).
  final SdcardBackup? backup;

  @override
  State<BoardPage> createState() => _BoardPageState();
}

class _BoardPageState extends State<BoardPage> {
  /// The wait for the first board.
  final _wait = LoadSteps();

  /// Also while the tab is hidden: the relay sends what waited offline and
  /// reads the changed cards' details on each board.
  StreamSubscription<Board>? _boards;

  /// The board as last read, for the page and the sheet that is open.
  final _live = ValueNotifier<Board?>(null);

  /// The read a tap on the notification waits for: until it is there the
  /// kept board would show the card where it was before.
  LoadSteps? _fresh;

  /// Whether the page is on screen: a hidden one is not drawn again.
  bool _shown = true;
  ViewState _state = const ViewState();
  final List<RelayFailed> _errors = [];
  RelayFailed? _last;
  Json? _usage;
  StreamSubscription<Json>? _usageSub;

  /// Draws the tiles' times again: a board that stays the same is not read
  /// twice.
  Timer? _minute;

  /// The new task form.
  late final _door = NewTaskDoor(
    context: context,
    relay: widget.relay,
    shares: widget.shares,
    board: () => _live.value,
    onError: _record,
    openCard: _open,
  );

  /// Cards whose Done manually tap the PC's board does not show yet.
  Set<String> _doneNow = {};

  @override
  void initState() {
    super.initState();
    _boards = _wait.follow(widget.relay.boards()).listen((b) {
      _live.value = b;
      if (_shown) setState(() {});
      _door.shared();
    });
    _usageSub = widget.usage?.listen((u) {
      _usage = u;
      if (_shown) setState(() {});
    });
    _minute = Timer.periodic(const Duration(minutes: 1), (_) {
      if (_shown) setState(() {});
    });
    widget.openCard?.addListener(_wanted);
    widget.needsYou?.addListener(_needsYou);
    if (widget.shares case final shares?) {
      shares.addListener(_door.shared);
      unawaited(shares.start());
    }
    if (widget.needsYou != null) scheduleMicrotask(_needsYou);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _shown = Visibility.of(context);
  }

  @override
  void dispose() {
    _minute?.cancel();
    widget.openCard?.removeListener(_wanted);
    widget.needsYou?.removeListener(_needsYou);
    widget.shares?.removeListener(_door.shared);
    unawaited(_boards?.cancel());
    unawaited(_usageSub?.cancel());
    _live.dispose();
    super.dispose();
  }

  Future<void> _needsYou() async {
    if (!mounted || !(widget.needsYou?.take() ?? false)) return;
    final load = LoadSteps(last: const []);
    setState(() {
      _state = _state.copyWith(column: 'needs_you');
      _fresh = load;
    });
    Board? read;
    try {
      read = await load.run(widget.relay.fresh).timeout(kFreshPatience);
    } on Object {
      read = null; // the kept board answers the tap
    }
    if (!mounted || _fresh != load) return;
    setState(() => _fresh = null);
    if (read != null) _live.value = read;
    final now = _live.value;
    if (now != null) _openOnly(now);
  }

  /// Opens the one card or session of [board] that waits for him; with more,
  /// or none, the column is the answer.
  void _openOnly(Board board) {
    final waits = deskCards(board).where((c) => c.marks.isNotEmpty).toList();
    if (waits.length != 1) return;
    final at = waits.single.address;
    final card = board.tasks.where((t) => cardAddress(t.id) == at).firstOrNull;
    // A sheet that is open (another card's) makes way for this one.
    Navigator.of(context).popUntil((route) => route.isFirst);
    if (card != null) return _open(card, still: true);
    final own = board.sessions.where((s) => sessionAddress(s.id) == at);
    widget.onSession?.call(own.first.id);
  }

  void _wanted() {
    if (widget.openCard?.value != null) setState(() {});
  }

  /// Opens the card the address names, after the frame; a card the board
  /// does not have is said so. The page's first picture waits for it.
  void _openWanted(Board read) {
    final id = widget.openCard?.value;
    if (id == null) return firstPicture.show();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || widget.openCard?.value != id) return;
      widget.openCard?.value = null;
      final card = read.tasks
          .where((t) => t.id == id || t.parts.any((p) => p.id == id))
          .firstOrNull;
      if (card != null) return _open(card, still: true); // it calls `show`
      firstPicture.show();
      _record(RelayFailed(code: 'no_card', error: 'no card $id on this board'));
    });
  }

  void _record(RelayFailed f) => setState(() {
    _errors.add(f);
    _last = f;
  });

  Future<void> _global(String kind, Map<String, dynamic> body) async {
    final out = await widget.relay.send(kind, body);
    if (out is RelayFailed) _record(out);
  }

  /// Done manually: the card moves to Done at the tap, back on a failure.
  Future<void> _doneManually(TaskCard card) async {
    unawaited(HapticFeedback.lightImpact());
    setState(() => _doneNow = {..._doneNow, card.id});
    final out = await widget.relay.send(kindOf('done-manually'), {
      'card': card.id,
      'args': const <String, dynamic>{},
    });
    if (out is! RelayFailed || !mounted) return;
    _record(out);
    setState(() => _doneNow = {..._doneNow}..remove(card.id));
  }

  Future<void> _copyErrors() => Clipboard.setData(
    ClipboardData(text: _errors.map((e) => '${e.code}: ${e.error}').join('\n')),
  );

  /// Shows [card]'s sheet; [still] is without the slide, a quarter of the
  /// second a page may take to load (DOCS-page-load.md).
  void _open(TaskCard card, {bool still = false}) => showModalBottomSheet<void>(
    context: context,
    sheetAnimationStyle: still ? AnimationStyle.noAnimation : null,
    routeSettings: RouteSettings(name: cardAddress(card.id)),
    isScrollControlled: true,
    // full screen, not Material 3's 640 dp wide sheet: all the room goes to
    // the session (kuhy, 2026-12-16)
    useSafeArea: true,
    constraints: const BoxConstraints(),
    showDragHandle: true,
    builder: (_) => CardSheet(
      card: card,
      relay: widget.relay,
      onError: _record,
      onDoneManually: _doneManually,
      live: _live,
    ),
  );

  Widget _column(ColumnView v, {int? columns}) => v.total == 0
      ? Center(
          child: Icon(
            columnIcon(v.column.id),
            key: const Key('empty-column'),
            size: AppSpacing.xxl * 2,
            color: context.shade(AppPalette.lineDark),
          ),
        )
      : BoardGrid(
          // the sort is in the key: a new order starts on its first page
          key: ValueKey('grid-${v.column.id}-${_state.sortOf(v.column.id).name}'),
          tiles: v.tiles,
          onOpen: _open,
          relay: widget.relay,
          onSession: widget.onSession,
          columns: columns,
        );

  /// The Running tab of a narrow window: what waits for him stays above what
  /// runs, also on its next pages. Each part gets room by its rows.
  Widget _pinned(List<ColumnView> view, ColumnView running) {
    Widget part(ColumnView v) => Expanded(
      // keyed: what runs keeps its page when the first card starts to wait
      key: ValueKey('part-${v.column.id}'),
      flex: (v.total / BoardGrid.across(context)).ceil().clamp(1, 3),
      child: _column(v),
    );
    return Column(
      children: [
        for (final v in view)
          if (v.column.id == 'needs_you' && v.total > 0) ...[
            part(v),
            const SizedBox(height: AppSpacing.sm),
          ],
        part(running),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final read = _live.value;
    if (_fresh ?? (read == null ? _wait : null) case final wait?) {
      return Center(child: LoadProgress(wait, what: 'the board'));
    }
    if (read == null) return const SizedBox.shrink();
    _openWanted(read);
    // a tap the PC's board shows as Done is no longer drawn by hand
    _doneNow = stillPending(read, _doneNow);
    final board = doneNow(read, _doneNow);
    final view = buildView(board, _state);
    final active = activeColumn(view, _state);
    final shown = view.firstWhere((v) => v.column.id == active);
    final width = MediaQuery.sizeOf(context).width;
    final wide = width >= kAllColumns;
    final last = _last;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: AppSpacing.sm),
      child: Column(
        children: [
          widget.header ??
              StatusStrip(
                board: board,
                usage: _usage,
                planWeeks: widget.planWeeks,
                onGateway: widget.onGateway,
                errors: _errors.length,
                onCredits: (on) => _global('credits_fallback', {
                  'args': {'enabled': on},
                }),
                onOverride: (model, effort, hours) => _global('run_override', {
                  'args': {
                    'model': model,
                    'effort': effort,
                    'hours': ?hours, // RTDB would drop a null
                  },
                }),
                onRefresh: () => _global('snapshot_refresh', const {}),
                onCopyErrors: _copyErrors,
              ),
          BackupBanner(backup: widget.backup ?? sdcardBackup),
          if (widget.notes case final notes?) NotesBanner(notes: notes),
          if (last != null) failureNote(last, key: const Key('board-failure')),
          Toolbar(
            board: board,
            state: _state,
            // with all columns on screen the button is not Done's
            sort: _state.sortOf(wide ? '' : active),
            onChanged: (s) => setState(() => _state = s),
            onNewTask: () => _door.open(
              repo: const {'', yours, suggested}.contains(_state.repo)
                  ? null
                  : _state.repo,
            ),
          ),
          ColumnTabs(
            view: view,
            active: wide ? null : active,
            onPick: (c) => setState(() => _state = _state.copyWith(column: c)),
          ),
          Expanded(
            child: wide
                ? Row(
                    children: [
                      for (final v in view)
                        Expanded(
                          child: _column(
                            v,
                            columns: (width / view.length ~/ _tileWidth).clamp(
                              1,
                              4,
                            ),
                          ),
                        ),
                    ],
                  )
                : active == 'running'
                ? _pinned(view, shown)
                : _column(shown),
          ),
        ],
      ),
    );
  }
}
