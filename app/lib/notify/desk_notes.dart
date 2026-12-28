/// The PC page's end of the board's pings (DOCS-native-app-relay-wake.md,
/// "Desktop"): a browser notification when a card newly asks kuhy something,
/// says it is finished, or fails. The page compares the boards it reads, by
/// the rules of the phone's pings (`server/todoimpl/relay/pinger.py`).
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/notify/desk_alerts_base.dart';
import 'package:todo_implementer/sync/http_relay.dart';
import 'package:todo_implementer/sync/page_address.dart';

/// More cards than this at once share one notification.
const kNotesAtOnce = 3;

/// The longest text under the title.
const _bodyMax = 200;

/// Why a card earns a notification; the first one names it.
enum DeskMark {
  /// Its run or its checks failed.
  failed('❌'),

  /// It says it is done.
  finished('✅'),

  /// It asks him something.
  needsYou('❓');

  const DeskMark(this.glyph);

  /// Drawn before the title.
  final String glyph;
}

/// What the board's banner says about the notifications.
enum DeskHint {
  /// The browser is still to be asked.
  ask,

  /// The browser allowed them but could not draw one.
  undrawn,
}

/// The note that answers his tap: he sees at once that they work.
const kNotesOnTitle = 'Notifications are on';

/// One card or one of his own sessions, as a notification names it.
typedef DeskCard = ({
  String address,
  String title,
  String text,
  Set<DeskMark> marks,
});

const _failed = {'run_failed', 'checks_failed'};

Set<DeskMark> _marks({
  required String column,
  required bool finished,
  String? category,
  String? needs,
}) => {
  if (column == 'needs_you' && category != 'auto')
    finished ? DeskMark.finished : DeskMark.needsYou,
  if (_failed.contains(needs)) DeskMark.failed,
};

/// The cards and sessions of [board], with what each one earns.
Iterable<DeskCard> deskCards(Board board) => [
  for (final t in board.tasks)
    (
      address: cardAddress(t.id),
      title: t.title,
      text: t.needs?.text ?? t.current,
      marks: _marks(
        column: t.column,
        finished: t.status == 'finished',
        category: t.needs?.category,
        needs: t.needs?.kind,
      ),
    ),
  for (final s in board.sessions)
    (
      address: sessionAddress(s.id),
      title: s.title,
      text: s.current,
      marks: _marks(column: s.column, finished: s.kind == 'finished'),
    ),
];

/// Raises the notifications of a served page.
class DeskNotes {
  /// Creates them over the boards [relay] reads.
  new({required this.relay, required this.alerts});

  /// The page's link to its server.
  final HttpRelay relay;

  /// The browser.
  final DeskAlerts alerts;

  /// What the board's banner says; null: nothing.
  late final ValueNotifier<DeskHint?> hint = ValueNotifier(_asking);

  DeskHint? get _asking =>
      alerts.permission == AlertPermission.unasked ? DeskHint.ask : null;

  /// What each card earned when last seen. One that left the board keeps its
  /// marks: back from a restart of the server it is no news.
  final Map<String, Set<DeskMark>> _seen = {};
  bool _first = true;
  StreamSubscription<Board>? _boards;
  void Function(String address)? _open;

  /// Listens to the boards; a click opens the card's address with [open].
  /// Called after the first frame: the board page's read comes first and
  /// counts for its loader.
  void start(void Function(String address) open) {
    if (_open != null) return;
    _open = open;
    _follow();
  }

  /// Asks the browser (a tap).
  Future<void> ask() async {
    await alerts.ask();
    hint.value = _asking;
    _follow();
    if (alerts.permission == AlertPermission.granted) {
      _show('/', kNotesOnTitle, 'A card that needs you or is done shows here');
    }
  }

  /// Without the permission nothing is read for it. The page keeps the
  /// listener for as long as it lives.
  void _follow() {
    if (relay.boardAway || alerts.permission != AlertPermission.granted) return;
    relay.boardAway = true;
    _boards = relay.boards().listen(_heard);
  }

  /// Stops listening. The page never calls it; a test does, or its board
  /// goes on being read in the tests that share its process.
  @visibleForTesting
  void stop() {
    unawaited(_boards?.cancel()); // awaited, it never ends on a fake clock
    _boards = null;
  }

  void _heard(Board board) {
    final news = <(DeskCard, DeskMark)>[];
    for (final card in deskCards(board)) {
      final fresh = card.marks.difference(_seen[card.address] ?? const {});
      _seen[card.address] = card.marks;
      if (DeskMark.values.where(fresh.contains).firstOrNull case final mark?) {
        news.add((card, mark));
      }
    }
    final first = _first;
    _first = false;
    if (first || alerts.watched) return;
    if (news.length > kNotesAtOnce) return _showMany(news);
    for (final (card, mark) in news) {
      final text = card.text.trim();
      _show(
        card.address,
        '${mark.glyph} ${card.title}',
        text.length > _bodyMax ? '${text.substring(0, _bodyMax)}…' : text,
      );
    }
  }

  void _showMany(List<(DeskCard, DeskMark)> news) => _show(
    '/',
    [
      for (final mark in DeskMark.values.reversed)
        if (news.where((n) => n.$2 == mark).length case final n when n > 0)
          '${mark.glyph} $n',
    ].join('   '),
    news.map((n) => n.$1.title).join('\n'),
  );

  void _show(String address, String title, String body) => alerts.show(
    tag: address,
    title: title,
    body: body,
    onTap: () => _open?.call(address),
    onFail: () => hint.value = DeskHint.undrawn,
  );
}
