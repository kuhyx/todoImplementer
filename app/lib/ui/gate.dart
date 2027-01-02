/// Not configured -> Google sign-in -> crdt-sync key -> the shell.
///
/// Nothing syncs before the key is open: the client refuses to send under
/// the e2e root while locked, and this gate shows only the lock button.
library;

import 'dart:async';

import 'package:crdt_sync_flutter/crdt_sync_flutter.dart'
    show E2ePassphraseButton;
import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:rtdb_relay/rtdb_relay.dart' show SignInOutcome;
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/sessions.dart' show Session;
import 'package:todo_implementer/shell/last_tab.dart';
import 'package:todo_implementer/shell/page_frame.dart';
import 'package:todo_implementer/shell/place.dart';
import 'package:todo_implementer/shell/shell.dart';
import 'package:todo_implementer/sync/http_relay.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/offline_relay.dart';
import 'package:todo_implementer/sync/page_address.dart';
import 'package:todo_implementer/sync/page_env.dart';
import 'package:todo_implementer/sync/services.dart';
import 'package:todo_implementer/ui/archive/archive_page.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/gateway/gateway_page.dart';
import 'package:todo_implementer/ui/issues/issues_page.dart';
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/sessions/sessions_page.dart';
import 'package:todo_implementer/ui/track/track_page.dart';
import 'package:todo_implementer/ui/usage/usage_page.dart';
import 'package:todo_implementer/ui/shade.dart';

/// The first wait before retrying an unreachable key server.
const kKeyRetryFirst = Duration(seconds: 2);

/// The longest wait between key retries.
const kKeyRetryMax = Duration(seconds: 60);

/// The gate in front of the shell.
class AppGate extends StatefulWidget {
  /// Creates the gate.
  const new({required this.services, this.address, super.key});

  /// Session, key gate and relay.
  final AppServices services;

  /// The browser's address, on the PC page only.
  final PageAddress? address;

  @override
  State<AppGate> createState() => _AppGateState();
}

class _AppGateState extends State<AppGate> {
  LoadSteps _sessionLoad = LoadSteps(last: const []);
  late Future<bool> _session = _look();
  LoadSteps _keyLoad = LoadSteps(last: const []);
  late Future<bool> _open = _unlock();
  Object? _signInError;

  /// The sign-in that runs; null while none does.
  LoadSteps? _signInLoad;

  /// The last unlock could not reach the key server (T2605): the board runs
  /// on its kept copy (offline-first) while the unlock is retried.
  bool _unreachable = false;
  Timer? _keyRetry;
  Duration _keyWait = kKeyRetryFirst;

  /// The boards the tab's name counts from, on the PC page only.
  StreamSubscription<Board>? _waits;

  /// A session card tapped on the board: the shell shows the Sessions page,
  /// which opens that session's sheet and clears it.
  late final _jump = ValueNotifier<String?>(switch (widget.services.page) {
    final page? when page.page == 'sessions' => page.hashValue('session'),
    _ => place.back('session'),
  });

  /// The note the address names: the Notes page opens it and clears it.
  late final _note = ValueNotifier<String?>(switch (widget.services.page) {
    final page? when page.page == 'archive' => page.hashValue('note'),
    _ => place.back('note'),
  });

  /// The session card he tapped last: its sheet opens on it when the list of
  /// sessions is behind the board.
  BoardSession? _tile;

  /// The card the address names: the board opens its sheet and clears it.
  late final _card = ValueNotifier<String?>(switch (widget.services.page) {
    final page? when page.page == null => page.hashValue('task'),
    _ => place.back('task'),
  });

  /// A tap on the home screen's widget, for the shell and the board.
  final _toBoard = BoardTap();

  @override
  void initState() {
    super.initState();
    widget.address?.wanted.addListener(_wish);
    if (widget.services.home case final home?) {
      home.addListener(_picked);
      unawaited(home.start());
    }
    if (widget.services.given case final given?) {
      given.addListener(_tapped);
      unawaited(given.start());
    }
    if (widget.address case final address?) {
      // After the first frame: the board page's read comes first and counts
      // for its loader.
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        widget.services.notes?.start(address.go);
        _waits = widget.services.relay.boards().listen(
          (board) => address.waits(board.waiting),
          onError: (Object _) {}, // the board page says it
        );
      });
    }
  }

  @override
  void dispose() {
    _keyRetry?.cancel();
    unawaited(_waits?.cancel());
    widget.address?.wanted.removeListener(_wish);
    widget.services.given?.removeListener(_tapped);
    widget.services.home?.removeListener(_picked);
    _toBoard.dispose();
    _jump.dispose();
    _card.dispose();
    _note.dispose();
    super.dispose();
  }

  /// Unlocks the key; an Exception is an unreachable server, not a wrong
  /// key, so it schedules a retry instead of showing the lock.
  Future<bool> _unlock() async {
    if (_keyLoad.isFinished) _keyLoad = LoadSteps(last: const []);
    try {
      return await _keyLoad.run(() async {
        final track = LoadSteps.current!.track(Steps.unlock);
        final open = await track.run(widget.services.gate!.unlock);
        if (open) unawaited(widget.services.push?.start());
        return open;
      });
    } on Exception {
      _unreachable = true;
      _keyRetry ??= Timer(_keyWait, _retryUnreachable);
      return false;
    }
  }

  /// Backoff retry of an unreachable unlock: open needs nothing more (the
  /// relay reconnects by itself); locked shows the lock view.
  Future<void> _retryUnreachable() async {
    _keyRetry = null;
    final doubled = _keyWait * 2;
    _keyWait = doubled > kKeyRetryMax ? kKeyRetryMax : doubled;
    _unreachable = false;
    final open = await _unlock();
    if (!mounted || _unreachable) return;
    setState(() {
      _open = Future.value(open);
    });
  }

  /// Looks for a stored session.
  Future<bool> _look() {
    if (_sessionLoad.isFinished) _sessionLoad = LoadSteps(last: const []);
    return _sessionLoad.run(() async {
      LoadSteps.current?.track(Steps.session);
      return await widget.services.auth!.hasSession();
    });
  }

  Future<void> _signIn() async {
    final load = LoadSteps(last: const []);
    setState(() {
      _signInLoad = load;
      _signInError = null;
    });
    Object? error;
    try {
      final outcome = await load.run(
        () => load
            .track(Steps.googleSignIn)
            .run(widget.services.auth!.signInWithGoogle),
      );
      if (outcome != SignInOutcome.signedIn) error = outcome;
    } on Object catch (e) {
      // `on Object`: the wrong-account guard and plugin Errors both show.
      error = e;
    }
    final session = _look()..ignore();
    setState(() {
      _signInLoad = null;
      _signInError = error;
      _session = session;
    });
  }

  void _retryKey() {
    // The FutureBuilder subscribes on the next frame; mark the error handled
    // now so a failed unlock is drawn, not reported as uncaught.
    final next = _unlock()..ignore();
    setState(() {
      _open = next;
    });
  }

  @override
  Widget build(BuildContext context) {
    // The PC page: the server that served it is the link, nothing to unlock.
    if (widget.services.page case final page?) {
      return PageFrame(
        page: page,
        relay: widget.services.relay as HttpRelay,
        child: _shell(),
      );
    }
    if (!widget.services.config.isComplete) {
      // Built without tool/write_firebase_config.dart values.
      return Scaffold(
        body: Center(
          child: Icon(
            Icons.settings_suggest_outlined,
            key: const Key('not-configured'),
            size: AppSpacing.xxl,
            color: context.tone(Tone.danger),
          ),
        ),
      );
    }
    return FutureBuilder<bool>(
      future: _session,
      builder: (context, session) {
        if (session.connectionState != ConnectionState.done) {
          return _Loading(_sessionLoad);
        }
        if (!(session.data ?? false)) return _signInView();
        return FutureBuilder<bool>(
          future: _open,
          builder: (context, open) {
            if (open.connectionState != ConnectionState.done) {
              return _Loading(_keyLoad);
            }
            if ((open.data ?? false) || _unreachable) {
              return _shell();
            }
            return _lockView('${open.error ?? widget.services.gate!.reason}');
          },
        );
      },
    );
  }

  /// The page the PC page's address asks for over the shell, if any.
  Widget? _first(PageEnv page) {
    final relay = widget.services.relay;
    if (page.page == 'gateway') return _gateway();
    if (page.page == 'issues') {
      return IssuesPage(relay: relay, task: page.hashValue('task') ?? '');
    }
    final run = page.hashValue('umbrella');
    return run == null ? null : TrackPage(relay: relay, card: run);
  }

  /// The browser went to another address (Back, Forward, a typed hash):
  /// opens what it names; the shell turns to its tab.
  void _wish() {
    final address = widget.address?.wanted.value;
    if (address == null) return;
    final page = widget.services.page?.at(address);
    if (page == null) return;
    if (_first(page) case final over?) return _push(over, address);
    if (page.page == null) _card.value = page.hashValue('task');
    if (page.page == 'sessions') _jump.value = page.hashValue('session');
    if (page.page == 'archive') _note.value = page.hashValue('note');
  }

  /// A tap on a task in the Tasks app: its card opens; a sheet that is open
  /// makes way for it, and the shell turns to the board.
  void _tapped() {
    Navigator.of(context).popUntil((route) => route.isFirst);
    _card.value = widget.services.given?.tapped;
  }

  /// A tap on the home screen's widget: its count opens that column, its row
  /// the card or the session. An open sheet makes way for it.
  void _picked() {
    final tap = widget.services.home?.tapped;
    if (tap == null) return;
    Navigator.of(context).popUntil((route) => route.isFirst);
    // So does one that still waits for its list (after an update).
    _card.value = _jump.value = _note.value = null;
    if (tap.what == 'session') {
      _jump.value = tap.id;
      return;
    }
    if (tap.what == 'card') _card.value = tap.id;
    // Its rows are what runs now.
    _toBoard.tapped(tap.what == 'column' ? tap.id : 'running');
  }

  void _push(Widget page, String address) => Navigator.of(context)
      .push(
        MaterialPageRoute<void>(
          settings: RouteSettings(name: address),
          builder: (_) => page,
        ),
      )
      .ignore();

  Widget _gateway() {
    final relay = widget.services.relay as HttpRelay;
    return GatewayPage(ask: relay.request, origin: relay.base.origin);
  }

  Widget _shell() {
    final s = widget.services;
    final page = s.page;
    final sessions = s.sessions;
    final usage = s.usage;
    final last = s.lastTab;
    // A tap that started the app wins over the tab he used last.
    final tapped =
        _toBoard.waits || _card.value != null || (s.push?.tap.waits ?? false);
    return Shell(
      jump: sessions == null ? null : _jump,
      home: Listenable.merge([s.push?.tap, s.given, _toBoard]),
      initial: page?.page ?? (tapped ? null : last?.page),
      onPage: last?.keepPage,
      first: page == null ? null : _first(page),
      address: widget.address,
      board: BoardPage(
        relay: s.relay,
        usage: usage?.usage(),
        planWeeks: usage == null ? null : () => usage.tokens('/plan-weeks', ''),
        openCard: _card,
        needsYou: s.push?.tap,
        toColumn: _toBoard,
        column: last?.column,
        onColumn: last?.keepColumn,
        shares: s.shares,
        notes: s.notes,
        onGateway: page == null ? null : () => _push(_gateway(), '/gateway'),
        onSession: sessions == null
            ? null
            : (session) {
                _tile = session;
                _jump.value = session.id;
              },
      ),
      sessions: sessions == null
          ? null
          : SessionsPage(
              feed: sessions,
              relay: s.relay,
              jump: _jump,
              known: (id) => switch (_tile) {
                final tile? when tile.id == id => Session.ofBoard(tile),
                _ => null,
              },
              queued: switch (s.relay) {
                final OfflineRelay r => r.queued,
                _ => null,
              },
            ),
      usage: usage == null ? null : UsagePage(relay: usage),
      archive: switch (s.archive) {
        final feed? => ArchivePage(feed: feed, jump: _note),
        null => null,
      },
    );
  }

  Widget _signInView() => Scaffold(
    body: Center(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          IconButton.filled(
            key: const Key('sign-in'),
            onPressed: _signInLoad == null ? _signIn : null,
            tooltip: 'signin',
            icon: const Icon(Icons.login),
          ),
          if (_signInLoad case final load?)
            LoadProgress(load, spoken: 'signin'),
          if (_signInError case final e?)
            Icon(
              Icons.error_outline,
              key: const Key('sign-in-error'),
              color: context.tone(Tone.danger),
              semanticLabel: '$e',
            ),
        ],
      ),
    ),
  );

  Widget _lockView(String why) => Scaffold(
    body: Center(
      child: Semantics(
        label: why,
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            E2ePassphraseButton(
              locked: true,
              onSaved: _retryKey,
              label: 'Passphrase',
            ),
            const SizedBox(width: AppSpacing.md),
            IconButton(
              key: const Key('unlock-retry'),
              tooltip: 'retry',
              icon: const Icon(Icons.refresh),
              onPressed: _retryKey,
            ),
          ],
        ),
      ),
    ),
  );
}

class _Loading extends StatelessWidget {
  const new(this.steps);

  final LoadSteps steps;

  @override
  Widget build(BuildContext context) =>
      Scaffold(body: Center(child: LoadProgress(steps)));
}
