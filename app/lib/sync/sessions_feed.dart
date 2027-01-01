/// The sessions page's link to the PC: the sessions node, brought up to
/// date each time `rev/sessions` moves, the session request kinds
/// (DOCS-native-app-relay.md, "Kinds", and
/// DOCS-native-app-relay-publish.md), and a session's
/// transcript: the newest page, older pages on scroll-up, and a poll of
/// what came after while a turn runs and the sheet is open.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/model/sessions.dart';
import 'package:todo_implementer/model/transcript.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/snap_reader.dart';

/// Every new sessions node, the current one first on listen.
typedef SessionsFeed = Stream<SessionList> Function();

/// The feed over RTDB: [snaps] reads the node and keeps it on the device,
/// [moves] is `RevWatcher.changesOf('sessions')` (a broadcast stream: each
/// listen of the feed re-listens it). The kept node comes first (offline
/// start).
///
/// A paused listener (the page is behind another tab) reads nothing (kuhy,
/// 2026-12-24: battery). Resumed, it reads once if the node moved; moves
/// during a read are one more read, not a queue of them.
SessionsFeed rtdbSessionsFeed({
  required SnapReader snaps,
  required Stream<int> moves,
}) => () {
  StreamSubscription<int>? sub;
  late final StreamController<SessionList> out;
  Json? last;
  int? rev; // the newest one the watcher reported
  var stale = true; // the node moved since it was last read
  var reading = false;
  var over = false; // no move can come any more

  Future<void> read() async {
    if (reading) return;
    reading = true;
    while (stale && out.hasListener && !out.isPaused) {
      stale = false;
      try {
        final node = await snaps.read('sessions', known: rev);
        if (node != null && !identical(node, last) && out.hasListener) {
          out.add(SessionList.fromJson(last = node));
        }
      } on Object {
        // The kept page (if any) stays; the next move or resume reads again.
        stale = true;
        break;
      }
    }
    reading = false;
    if (over && !out.isPaused && !out.isClosed) unawaited(out.close());
  }

  out = StreamController<SessionList>(
    onListen: () {
      last = snaps.kept('sessions');
      if (last case final kept?) out.add(SessionList.fromJson(kept));
      sub = moves.listen(
        (moved) {
          rev = moved;
          stale = true;
          unawaited(read());
        },
        onDone: () {
          over = true;
          unawaited(read());
        },
      );
      unawaited(read());
    },
    onResume: () => unawaited(read()),
    onCancel: () => sub?.cancel(),
  );
  return out.stream;
};

/// A session request kind (`session_<verb>`).
enum SessionVerb {
  /// Open a terminal per session on the PC.
  resume,

  /// Set (`done`) or clear (null) the manual mark.
  mark,

  /// Move the transcripts to the trash.
  delete,

  /// Hand the stalled session to the board as a started task.
  handoff;

  /// The relay kind.
  String get kind => 'session_$name';
}

/// What the server answered, as the page draws it (web `Outcome`).
enum OutcomeKind {
  /// Done.
  ok,

  /// The guard refused it; nothing changed.
  refused,

  /// No network: kept in the outbox and sent once on the next sync.
  queued,

  /// It could not be attempted (or the relay failed).
  failed,
}

/// One answer: its [kind] is drawn as a glyph, [summary] is screen-reader
/// text and what copy-errors collects (textgate).
typedef SessionOutcome = ({OutcomeKind kind, String summary});

/// Maps a relay outcome of a session kind (data = the HTTP `result` body).
SessionOutcome sessionOutcome(RelayOutcome out) => switch (out) {
  // OfflineRelay's answer for a write it kept in the outbox.
  RelayOk(:final data) when flag(data, 'queued') => (
    kind: OutcomeKind.queued,
    summary: 'unsent',
  ),
  // The relay drops a 200 body's `ok: true` (relay/bridge.py data_of) and
  // keeps an `ok: false`: no `ok` over the relay is a success.
  RelayOk(:final data) when flag(data, 'ok') || !data.containsKey('ok') => (
    kind: OutcomeKind.ok,
    summary: str(data, 'summary'),
  ),
  RelayOk(:final data) => (
    kind: flag(data, 'refused') ? OutcomeKind.refused : OutcomeKind.failed,
    summary: [
      str(data, 'summary'),
      str(data, 'stderr'),
    ].where((s) => s.isNotEmpty).join('\n'),
  ),
  RelayFailed(:final code, :final error) => (
    kind: OutcomeKind.failed,
    summary: '$code: $error',
  ),
};

/// The body of [verb] over [ids] (one id or many, per `one_or_many`).
/// [unmark] sends `mark: null`; the sealer prunes it and the worker reads
/// the missing `mark` as null (T2041).
Json sessionBody(SessionVerb verb, List<String> ids, {bool unmark = false}) {
  final target = ids.length == 1 ? {'id': ids.single} : {'ids': ids};
  return {
    'args': {
      ...target,
      if (verb == SessionVerb.mark) 'mark': unmark ? null : 'done',
    },
  };
}

/// Send a prompt into a session (`sessions.schema.json#/$defs/send_body`).
const kSessionSend = 'session_send';

/// Start a new session (`$defs/new_body`).
const kSessionNew = 'session_new';

/// Stop the phone turn running in a session (`$defs/stop_body`).
const kSessionStop = 'session_stop';

/// Allow or Deny the prompt a session waits at (`$defs/answer_body`).
const kSessionAnswer = 'session_answer';

/// Read one transcript page (`$defs/transcript`).
const kSessionTranscript = 'session_transcript';

/// The `session_send` body: [images] are `{data_b64}` items, image N being
/// `[Image #N]` in [text].
Json sendBody(String id, String text, [List<Json> images = const []]) => {
  'args': {'id': id, 'text': text, if (images.isNotEmpty) 'images': images},
};

/// The `session_new` body.
Json newBody(
  String repo,
  String model,
  String text, [
  List<Json> images = const [],
]) => {
  'args': {
    'repo': repo,
    'model': model,
    'text': text,
    if (images.isNotEmpty) 'images': images,
  },
};

/// The `session_stop` body.
Json stopBody(String id) => {
  'args': {'id': id},
};

/// The `session_answer` body: [ask] is the id of the prompt kuhy saw.
Json answerBody(String id, String ask, {required bool allow}) => {
  'args': {'id': id, 'ask': ask, 'allow': allow},
};

/// The prompts queued offline for session [id] in [outbox] (the outbox's
/// items), oldest first: the sheet shows them as unsent.
List<String> unsentPrompts(List<Json> outbox, String id) => [
  for (final q in outbox)
    if (q['kind'] == kSessionSend)
      if (objOr(objOr(q, 'body') ?? const {}, 'args') case final a?)
        if (a['id'] == id) str(a, 'text'),
];

/// Sends one relay request (the board relay's `send`).
typedef RelaySend = Future<RelayOutcome> Function(
  String kind,
  Json body, {
  Duration? timeout,
  String? rid,
});

/// How often an open sheet asks for new lines while a turn runs.
const kTranscriptPoll = Duration(seconds: 3);

/// How long one transcript read waits for the PC worker.
const kTranscriptPatience = Duration(seconds: 15);

/// A sent message is matched to the prompt that took it in by this much of
/// its longest stretch outside `[Image #N]` tags (the PC may swap a tag for
/// the image's path).
const kSentMatchChars = 200;

final _imageTag = RegExp(r'\[Image #\d+\]');
final _spaces = RegExp(r'\s+');

String _squash(String text) => text.replaceAll(_spaces, ' ').trim();

/// The part of a sent [text] its prompt must hold.
String sentKey(String text) {
  final parts = text.split(_imageTag).map(_squash).toList()
    ..sort((a, b) => b.length.compareTo(a.length));
  final longest = parts.firstOrNull ?? '';
  return longest.length > kSentMatchChars
      ? longest.substring(0, kSentMatchChars)
      : longest;
}

/// Messages sent to a session that no prompt read since holds yet, where its
/// transcript ended at the first of them (null: not read yet), and when the
/// last one went.
typedef KeptSent = ({List<String> texts, int? from, DateTime at});

/// [KeptSent] by session id, for as long as the app runs: a sheet closed and
/// opened again mid-turn still shows them (kuhy, 2027-01-01: "when i opened
/// the task it was gone").
final keptSent = <String, KeptSent>{};

/// A claude that does nothing this long after a send has taken it in.
const kSentGrace = Duration(seconds: 60);

/// Session [id]'s transcript as the sheet shows it. [open] reads the newest
/// page, [older] the page before it, and while a turn runs a poll every
/// [every] reads what came after; [close] (the sheet closing) and a page
/// saying the turn ended stop it. A message sent from the sheet stays in
/// [sent] until a newly read prompt holds it: Claude Code takes a message
/// typed mid-turn in only at its next step (kuhy, 2026-12-16: "it usually
/// does NOT show what I send").
class TranscriptFeed extends ChangeNotifier {
  /// Creates the feed; nothing is read before [open].
  /// [first] is a wait already under way (the card's), which it then ends.
  new(this.id, this.send, {this.every = kTranscriptPoll, LoadSteps? first})
    : first = first ?? LoadSteps();

  /// The session.
  final String id;

  /// Where the reads go.
  final RelaySend send;

  /// The poll interval.
  final Duration every;

  /// The entries loaded so far, oldest first.
  List<TranscriptEntry> entries = const [];

  /// The last refusal of a read; cleared by the next answer.
  RelayFailed? failure;

  /// The first page has come.
  bool loaded = false;

  /// Older entries exist.
  bool more = false;

  /// A turn runs: the poll goes on.
  bool running = false;

  /// The wait for the first page.
  LoadSteps first;

  /// The wait for an older page, null while none is read.
  LoadSteps? olderLoad;

  /// An older page is being read.
  bool get loadingOlder => olderLoad != null;

  /// Messages sent from this sheet, or the one before it, that no prompt read
  /// since holds yet, oldest first.
  late List<String> sent = keptSent[id]?.texts ?? const [];

  int _start = 0;
  int _end = 0;
  bool _closed = false;
  Timer? _timer;

  /// The poll is armed.
  bool get polling => _timer != null;

  Future<TranscriptPage?> _read(Json extra) async {
    final out = await send(kSessionTranscript, {
      'id': id,
      ...extra,
    }, timeout: kTranscriptPatience);
    if (_closed) return null;
    switch (out) {
      case RelayOk(:final data):
        failure = null;
        return TranscriptPage.fromJson(data);
      case final RelayFailed f:
        failure = f;
        notifyListeners();
        return null;
    }
  }

  /// Reads the newest page and polls while its turn runs.
  Future<void> open() async {
    if (first.isFinished) first = LoadSteps(); // asked again after a failure
    final page = identical(LoadSteps.current, first)
        ? await _read(const {})
        : await first.run(() => _read(const {}));
    if (page == null) return;
    final kept = keptSent[id];
    final from = kept?.from;
    if (from == null) _arrived(page.entries);
    entries = foldEntries(const [], page.entries);
    _start = page.start;
    _end = page.end;
    more = page.more;
    running = page.running;
    loaded = true;
    if (kept != null && from != null) {
      if (!running && DateTime.now().difference(kept.at) > kSentGrace) {
        _wait(const []);
      } else {
        notifyListeners(); // the page shows while the rest is read
        final since = await _read({'after': from});
        if (_closed) return;
        _arrived(since?.entries ?? const []);
        running = running || sent.isNotEmpty;
      }
    }
    _arm();
    notifyListeners();
  }

  /// Reads the page before the oldest one loaded (scrolling up).
  Future<void> older() async {
    if (!loaded || !more || loadingOlder || _closed) return;
    final load = olderLoad = LoadSteps();
    notifyListeners();
    final page = await load.run(() => _read({'before': _start}));
    olderLoad = null;
    if (page == null) return;
    entries = foldEntries(page.entries, entries);
    _start = page.start;
    more = page.more;
    notifyListeners();
  }

  /// A turn was sent, stopped or seen running: poll until a page says it
  /// ended (a stop gets one more read, which shows where it ended). A sent
  /// [text] shows as sent until a prompt holding it is read.
  /// After [close] the text is kept for the next sheet.
  void follow({String text = ''}) {
    final said = text.trim().isNotEmpty;
    if (said) _wait([...sent, _squash(text)], at: DateTime.now());
    if (_closed) return;
    running = true;
    if (said) notifyListeners();
    if (!loaded) return;
    _arm();
  }

  void _arm() {
    if (_closed || !running || _timer != null) return;
    _timer = Timer(every, () async {
      await _poll();
      _timer = null;
      _arm();
    });
  }

  Future<void> _poll() async {
    final page = await _read({'after': _end});
    if (page == null) return; // offline or refused: try again next tick
    _arrived(page.entries);
    entries = foldEntries(entries, page.entries);
    _end = page.end;
    running = page.running;
    notifyListeners();
  }

  /// Each newly read prompt takes the first sent message it holds off [sent].
  void _arrived(List<TranscriptEntry> fresh) {
    for (final e in fresh) {
      if (e.kind != EntryKind.prompt) continue;
      final text = _squash(e.text);
      final at = sent.indexWhere((m) => text.contains(sentKey(m)));
      if (at >= 0) _wait([...sent]..removeAt(at));
    }
  }

  /// [texts] are the messages that wait now, here and for the next sheet.
  void _wait(List<String> texts, {DateTime? at}) {
    sent = texts;
    final was = keptSent.remove(id);
    final last = at ?? was?.at;
    if (texts.isEmpty || last == null) return;
    final from = was == null ? (loaded ? _end : null) : was.from;
    keptSent[id] = (texts: texts, from: from, at: last);
  }

  /// The sheet closed: no more reads.
  void close() {
    _closed = true;
    _timer?.cancel();
    _timer = null;
  }

  @override
  void dispose() {
    close();
    super.dispose();
  }
}
