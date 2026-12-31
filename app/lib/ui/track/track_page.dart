/// The live tracking view of one umbrella run: read at once, then every 5 s.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/page_address.dart';
import 'package:todo_implementer/ui/board/glyphs.dart';
import 'package:todo_implementer/ui/issues/issues_page.dart';
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/track/track_parts.dart';

/// How often the view reads the run again.
const kTrackPoll = Duration(seconds: 5);

/// How long one read may take.
const kTrackTimeout = Duration(seconds: 30);

/// Opens the tracking view of the umbrella [card] over the whole screen.
Future<void> openTrackPage(
  BuildContext context,
  BoardRelay relay,
  String card,
) => Navigator.of(context).push(
  MaterialPageRoute<void>(
    settings: RouteSettings(name: trackAddress(card)),
    builder: (_) => TrackPage(relay: relay, card: card),
  ),
);

/// Tracks the umbrella [card].
class TrackPage extends StatefulWidget {
  /// Creates the view.
  const new({required this.relay, required this.card, super.key});

  /// The link to the PC.
  final BoardRelay relay;

  /// The umbrella's card id.
  final String card;

  @override
  State<TrackPage> createState() => _TrackPageState();
}

class _TrackPageState extends State<TrackPage> {
  final Set<String> _open = {};
  Timer? _timer;
  Json? _track;
  RelayFailed? _failed;

  @override
  void initState() {
    super.initState();
    unawaited(_read());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  /// The next read waits for this one's answer: a slow link never piles up.
  LoadSteps _wait = LoadSteps();

  Future<void> _read() async {
    if (_wait.isFinished) _wait = LoadSteps();
    final out = await _wait.run(
      () => widget.relay.send('umbrella', {
        'card': widget.card,
      }, timeout: kTrackTimeout),
    );
    if (!mounted) return;
    setState(() {
      switch (out) {
        case RelayOk(:final data):
          _track = data;
          _failed = null;
        case final RelayFailed f:
          _failed = f;
      }
    });
    _timer = Timer(kTrackPoll, () => unawaited(_read()));
  }

  void _toggle(String key) =>
      setState(() => _open.remove(key) || _open.add(key));

  void _log(String id) => Navigator.of(context, rootNavigator: true).push(
    MaterialPageRoute<void>(
      fullscreenDialog: true,
      builder: (_) => _LogView(relay: widget.relay, card: widget.card, log: id),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final track = _track;
    final now = DateTime.now().millisecondsSinceEpoch / 1000;
    final expand = (has: _open.contains, toggle: _toggle);
    final groups = objs(
      objOr(track ?? const {}, 'issues') ?? const {},
      'groups',
    );
    final title = str(track ?? const {}, 'title');
    return AppPage(
      name: title,
      body: track == null
          ? Center(
              child: switch (_failed) {
                null => LoadProgress(_wait),
                final f => Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    failureGlyph(f, key: const Key('track-failed')),
                    failureWords(f),
                  ],
                ),
              },
            )
          : ListView(
              padding: const EdgeInsets.all(AppSpacing.md).add(AppPage.room),
              children: [
                if (_failed case final f?)
                  failureGlyph(f, key: const Key('track-failed')),
                Text(title, style: Theme.of(context).textTheme.titleMedium),
                TrackHead(track: track, now: now),
                const Divider(),
                TrackRounds(rounds: objs(track, 'rounds')),
                const Divider(),
                for (final kid in objs(track, 'kids'))
                  TrackKid(
                    key: Key('kid-${str(kid, 'id')}'),
                    kid: kid,
                    now: now,
                    expand: expand,
                    onLog: () => _log(str(kid, 'id')),
                  ),
                if (groups.isNotEmpty) ...[
                  const Divider(),
                  IconButton(
                    key: const Key('track-issues'),
                    tooltip: 'issues',
                    alignment: Alignment.centerLeft,
                    icon: const Icon(Icons.bug_report_outlined),
                    onPressed: () =>
                        openIssuesPage(context, widget.relay, widget.card),
                  ),
                ],
                for (final g in groups)
                  TrackIssueGroup(group: g, expand: expand),
              ],
            ),
    );
  }
}

class _LogView extends StatelessWidget {
  new({required this.relay, required this.card, required this.log});

  final BoardRelay relay;
  final String card;
  final String log;
  final _load = LoadSteps();
  late final Future<RelayOutcome> _reply = _load.run(
    () => relay.send('umbrella_log', {
      'card': card,
      'log': log,
    }, timeout: kTrackTimeout),
  );

  @override
  Widget build(BuildContext context) => AppPage(
    name: 'log',
    body: FutureBuilder<RelayOutcome>(
      future: _reply,
      builder: (context, reply) => switch (reply.data) {
        null => Center(child: LoadProgress(_load, spoken: 'the log')),
        RelayOk(:final data) => SingleChildScrollView(
          padding: const EdgeInsets.all(AppSpacing.md).add(AppPage.room),
          child: SelectableText(str(data, 'text')),
        ),
        final RelayFailed f => Center(
          child: failureNote(f, key: const Key('log-failed')),
        ),
      },
    ),
  );
}
