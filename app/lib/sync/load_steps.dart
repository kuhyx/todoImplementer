/// What one wait is made of: how many steps, which one runs, how much of it is
/// done and since when (kuhy, 2026-12-24: every loading split into its smallest
/// steps, with a progress bar and the time so far).
///
/// The page makes a [LoadSteps] and does its work inside [LoadSteps.run]. The
/// relay below finds it in the Zone and reports each step as it really
/// happens, so no signature in between carries it.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';

/// One step of a wait, in the words the user reads.
enum LoadStep {
  /// Before any relay said what it does.
  wait('Waiting for the answer'),

  /// The request's body is sealed with the e2e key.
  seal('Encrypting the request'),

  /// The Firebase id token, refreshed when it is old.
  signIn('Checking the sign-in'),

  /// The request is on its way to the database.
  write('Sending the request'),

  /// Written; the PC has not taken it yet.
  claim('Waiting for the PC to take it'),

  /// The PC took it and works on the answer.
  work('The PC prepares the answer'),

  /// Asked over HTTP, no answer yet.
  ask('Asking the server'),

  /// The answer's bytes arrive.
  download('Downloading'),

  /// Decrypting and reading the answer.
  open('Reading the answer'),

  /// The page draws it.
  show('Showing it'),

  /// App start: the login a reinstall lost.
  login('Restoring the login'),

  /// App start: this install's id.
  device('Reading the device id'),

  /// App start: the lists kept on the phone.
  kept('Opening the saved lists'),

  /// App start: writes that were never sent.
  unsent('Looking for unsent changes'),

  /// The gate: is somebody signed in.
  session('Looking for the sign-in'),

  /// Sign-in: Google's own account picker, up to its token.
  google('Waiting for Google'),

  /// Sign-in: Firebase takes the Google token and opens the session.
  exchange('Signing in to the database'),

  /// The gate: the encryption key's file.
  keyFile('Getting the encryption key'),

  /// The gate: the key is opened with the passphrase.
  keyOpen('Opening the encryption key'),

  /// Files picked on the device are read.
  readFiles('Reading the files');

  const new(this.words);

  /// What the user reads.
  final String words;
}

/// What [LoadStep.write] waits for (kuhy, 2026-12-29: 7fedabfb-4).
enum SendPhase {
  /// No connection yet: a new one, or the phone's network is away.
  connect('connecting'),

  /// The body goes out.
  upload('uploading'),

  /// All of it is out, the database said nothing yet.
  reply('waiting for the first reply');

  const new(this.words);

  /// What the user reads.
  final String words;
}

/// The steps of the waits this app knows.
abstract final class Steps {
  /// A request the PC worker answers over the database.
  static const phoneRequest = [
    LoadStep.seal,
    LoadStep.signIn,
    LoadStep.write,
    LoadStep.claim,
    LoadStep.work,
  ];

  /// A node read straight from the database.
  static const phoneRead = [
    LoadStep.signIn,
    LoadStep.ask,
    LoadStep.download,
    LoadStep.open,
  ];

  /// A request of the PC page.
  static const pageRequest = [LoadStep.ask, LoadStep.download, LoadStep.open];

  /// The app's start on the phone.
  static const start = [
    LoadStep.login,
    LoadStep.device,
    LoadStep.kept,
    LoadStep.unsent,
  ];

  /// The key gate's first look.
  static const session = [LoadStep.session];

  /// The sign-in the user asked for; a [session] look follows.
  static const googleSignIn = [LoadStep.google, LoadStep.exchange];

  /// The key gate's unlock.
  static const unlock = [
    LoadStep.signIn,
    LoadStep.ask,
    LoadStep.download,
    LoadStep.keyOpen,
  ];
}

/// One request's way through its [steps]; made by [LoadSteps.track].
class LoadTrack {
  new _(this._owner, this.steps) : _began = _owner._clock();

  final LoadSteps _owner;

  /// The steps, in the order they run.
  final List<LoadStep> steps;

  int _at = 0;
  int _bytes = 0;
  int? _of;
  SendPhase? _phase;
  DateTime _began;

  /// How long each step behind it took; one that was skipped has none.
  final Map<LoadStep, Duration> lengths = {};

  /// Told each step that ended and its length (`step_times.dart`).
  static void Function(LoadStep step, Duration length)? onEnd;

  /// The step that runs; null once every step is behind.
  LoadStep? get step => isDone ? null : steps[_at];

  /// How long the step that runs takes so far.
  Duration get stepElapsed => _owner._clock().difference(_began);

  /// What the sending waits for, while it runs.
  SendPhase? get phase => _phase;

  void _end() {
    final now = _owner._clock();
    final took = lengths[steps[_at]] = now.difference(_began);
    onEnd?.call(steps[_at], took);
    _began = now;
    _bytes = 0;
    _of = null;
    _phase = null;
  }

  /// Sends the request once more over a new connection; null when the one
  /// who sends it cannot.
  VoidCallback? retry;

  /// Gives the request up; null when the one who sends it cannot.
  VoidCallback? cancel;

  /// Told each time the sending moves on.
  VoidCallback? onMoved;

  final Completer<void> _dropped = Completer();

  /// Completes when what still goes out for it is of no use any more.
  Future<void> get dropped => _dropped.future;

  /// Whether nothing more may go out for it.
  bool get isDropped => _dropped.isCompleted;

  /// Stops what still goes out for it.
  void drop() {
    if (!isDropped) _dropped.complete();
  }

  /// The sending is at [phase]; [bytes] of [of] are out.
  void sending(SendPhase phase, {int bytes = 0, int? of}) {
    if (step != LoadStep.write) return;
    _phase = phase;
    _bytes = bytes;
    _of = of;
    onMoved?.call();
    _owner._changed();
  }

  /// The track the running code reports to, null outside one.
  static LoadTrack? get current => Zone.current[#loadTrack] as LoadTrack?;

  /// Whether every step is behind it.
  bool get isDone => _at >= steps.length;

  /// Runs [work] with this as [current].
  T run<T>(T Function() work) => runZoned(work, zoneValues: {#loadTrack: this});

  /// [step] runs now. A step that is not planned, or already behind (a second
  /// try), changes nothing: a bar never goes back.
  void at(LoadStep step) {
    final index = steps.indexOf(step);
    if (index <= _at) return;
    _end();
    _at = index;
    _owner._changed();
  }

  /// [bytes] of the answer are here, [of] in all when known. A browser counts
  /// the bytes unpacked and names the packed size: then the size is no use.
  void got(int bytes, {int? of}) {
    if (isDone || steps[_at] != LoadStep.download) return;
    _bytes = bytes;
    _of = of != null && of >= bytes ? of : null;
    _owner._changed();
  }

  /// The answer's last byte is here: what follows [LoadStep.download] runs.
  void loaded() {
    final next = steps.indexOf(LoadStep.download) + 1;
    if (next > 0 && next < steps.length) at(steps[next]);
  }

  /// Every step is done.
  void done() {
    if (isDone) return;
    _end();
    _at = steps.length;
    _owner._changed();
  }

  double get _part => switch (_of) {
    final of? when !isDone && of > 0 => _bytes / of,
    _ => 0,
  };

  String get _words {
    final words = [steps[_at].words, ?_phase?.words].join(': ');
    if (_bytes == 0) return words;
    return switch (_of) {
      final of? => '$words, ${_kb(_bytes)} of ${_kb(of)} KB',
      null => '$words, ${_kb(_bytes)} KB',
    };
  }

  static int _kb(int bytes) => (bytes / 1024).ceil();
}

/// The steps of one wait on a page.
class LoadSteps extends ChangeNotifier {
  /// Creates the wait: [requests] asked one after the other, then what the
  /// page does itself, [last].
  new({
    this.requests = 1,
    this.last = const [LoadStep.show],
    DateTime Function()? clock,
  }) : _clock = clock ?? DateTime.now {
    _since = _clock();
  }

  /// How many requests the work sends (more may come: the total grows).
  int requests;

  /// [count] requests are still to come in this wait: said as soon as it is
  /// known, so that the bar need not go back.
  void more(int count) {
    requests = _tracks.length + count;
    _changed();
  }

  /// The page's own steps after the answers.
  final List<LoadStep> last;

  final DateTime Function() _clock;
  late DateTime _since;
  final List<LoadTrack> _tracks = [];
  bool _finished = false;
  bool _told = false;

  /// The wait the running code belongs to; null outside one, in background
  /// work ([aside]) and once it is over.
  static LoadSteps? get current {
    final steps = Zone.current[#loadSteps] as LoadSteps?;
    return steps == null || steps._finished ? null : steps;
  }

  /// Runs [work] so that nothing in it counts for the wait around it.
  static T aside<T>(T Function() work) =>
      runZoned(work, zoneValues: {#loadSteps: null, #loadTrack: null});

  /// Runs [work] as this wait; it is over when the work is.
  Future<T> run<T>(Future<T> Function() work) async {
    _since = _clock();
    try {
      return await runZoned(work, zoneValues: {#loadSteps: this});
    } finally {
      finish();
    }
  }

  /// Follows [stream] as this wait; it is over with the first event.
  Stream<T> follow<T>(Stream<T> stream) {
    StreamSubscription<T>? sub;
    late final StreamController<T> out;
    out = StreamController<T>(
      onListen: () => runZoned(() {
        _since = _clock();
        sub = stream.listen(
          (event) {
            finish();
            out.add(event);
          },
          onError: (Object error, StackTrace trace) {
            finish();
            out.addError(error, trace);
          },
          onDone: () {
            finish();
            unawaited(out.close());
          },
        );
      }, zoneValues: {#loadSteps: this}),
      onPause: () => sub?.pause(),
      onResume: () => sub?.resume(),
      onCancel: () => sub?.cancel(),
    );
    return out.stream;
  }

  /// A request of this wait goes through [steps] from now on.
  LoadTrack track(List<LoadStep> steps) {
    final track = LoadTrack._(this, steps);
    if (!_finished) {
      _tracks.add(track);
      _changed();
    }
    return track;
  }

  /// The wait is over; what still runs in its zone no longer counts.
  void finish() {
    if (_finished) return;
    _finished = true;
    _changed();
  }

  /// Whether the wait is over.
  bool get isFinished => _finished;

  /// Time since the wait began.
  Duration get elapsed => _clock().difference(_since);

  int get _each => _tracks.isEmpty ? 1 : _tracks.first.steps.length;

  int get _missing => _tracks.length < requests ? requests - _tracks.length : 0;

  /// How many steps there are.
  int get total =>
      _tracks.fold(0, (sum, track) => sum + track.steps.length) +
      _missing * _each +
      last.length;

  /// How many steps are behind.
  int get behind =>
      _finished ? total : _tracks.fold(0, (sum, track) => sum + track._at);

  LoadTrack? get _running {
    for (final track in _tracks) {
      if (!track.isDone) return track;
    }
    return null;
  }

  /// The requests of this wait so far, in the order they were sent.
  List<LoadTrack> get tracks => List.unmodifiable(_tracks);

  /// The request that runs; null between two and once the wait is over.
  LoadTrack? get running => _finished ? null : _running;

  /// The running step's number, from 1.
  int get number => behind < total ? behind + 1 : total;

  /// How much of the whole is done, 0 to 1.
  double get value {
    if (total == 0) return 1;
    final part = _finished ? 0.0 : _running?._part ?? 0.0;
    return ((behind + part) / total).clamp(0, 1).toDouble();
  }

  /// The running step in words.
  String get words {
    if (_finished) return last.isEmpty ? '' : last.last.words;
    final running = _running;
    if (running != null) return running._words;
    if (_missing > 0 || last.isEmpty) return LoadStep.wait.words;
    return last.first.words;
  }

  // Told in a microtask: a step may begin inside a build, where a listener
  // must not mark itself dirty.
  void _changed() {
    if (_told) return;
    _told = true;
    scheduleMicrotask(() {
      _told = false;
      notifyListeners();
    });
  }
}
