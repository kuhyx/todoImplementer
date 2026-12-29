/// The home screen widget's end in the app (DOCS-native-app-widget.md): says
/// what `Widget.kt` shows, and takes the taps on it.
library;

import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart' show WidgetsFlutterBinding;
import 'package:http/http.dart' as http;
import 'package:rtdb_relay/rtdb_relay.dart';
import 'package:todo_implementer/config/firebase_config.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/board_view.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/shell/night_lock.dart';
import 'package:todo_implementer/sync/layout.dart';
import 'package:todo_implementer/sync/snap_reader.dart';

/// What he tapped on the widget: a `card` or a `session` by its id, or a
/// `column`.
typedef WidgetTap = ({String what, String id});

/// The step a running [card] is at: the part it works on, else its last words.
String widgetStep(TaskCard card) {
  final line = cardLine(card);
  return line.isEmpty || line == card.repo?.split('/').last
      ? card.current
      : line;
}

/// What the widget shows of [board], read at [at]: the board's own counts and
/// its Running column. At night it shows nothing of it, as the app does.
Json widgetBoard(Board board, DateTime at) {
  if (isNight(at)) return const {'closed': true};
  final tiles = {
    for (final v in buildView(board, const ViewState())) v.column.id: v.tiles,
  };
  String two(int n) => '$n'.padLeft(2, '0');
  return {
    for (final column in const ['running', 'needs_you', 'done'])
      column: tiles[column]?.length ?? 0,
    'at': '${two(at.hour)}:${two(at.minute)}',
    'rows': [
      for (final t in tiles['running'] ?? const <BoardTile>[])
        switch (t) {
          (:final card?, session: _) => {
            'what': 'card',
            'id': card.id,
            'title': card.title,
            'step': widgetStep(card),
          },
          (card: _, :final session) => {
            'what': 'session',
            'id': session!.id,
            'title': session.title,
            'step': session.current,
          },
        },
    ],
  };
}

/// Keeps the widget up to date, and fires when he taps on it.
class HomeWidget extends ChangeNotifier {
  /// Creates the link; [read] is the board as it is now, null when unknown.
  new({
    required this.read,
    this.channel = const MethodChannel('todoimpl/widget'),
  });

  /// Reads the board.
  final Future<Board?> Function() read;

  /// `Widget.kt`.
  final MethodChannel channel;

  /// What he tapped last.
  WidgetTap? tapped;

  String? _last;
  Future<void>? _reads;

  /// Answers the widget's asks from here on.
  void listen() => channel.setMethodCallHandler((call) async {
    switch (call.method) {
      case 'refresh':
        await refresh();
      case 'open':
        _open(call.arguments);
    }
  });

  /// [listen], and takes the tap that started the app.
  Future<void> start() async {
    listen();
    try {
      _open(await channel.invokeMethod<Object?>('opened'));
    } on Object catch (e) {
      debugPrint('TodoImpl: did the widget start the app: $e');
    }
  }

  void _open(Object? tap) {
    if (tap case {'what': final String what, 'id': final String id}) {
      tapped = (what: what, id: id);
      notifyListeners();
    }
  }

  /// Reads the board again and shows it. Asks at the same time share one
  /// read; at night there is none.
  Future<void> refresh() =>
      _reads ??= _refresh().whenComplete(() => _reads = null);

  Future<void> _refresh() async {
    if (isNight(nightClock())) {
      await _show(const {'closed': true});
    } else if (await read() case final board?) {
      await from(board);
    }
  }

  /// Shows [board].
  Future<void> from(Board board) => _show(widgetBoard(board, nightClock()));

  Future<void> _show(Json shown) async {
    final json = jsonEncode(shown);
    if (json == _last) return; // a board comes many times a minute
    _last = json;
    try {
      await channel.invokeMethod<void>('show', json);
    } on Object catch (e) {
      _last = null; // the next board tries again
      debugPrint('TodoImpl: no board for the widget: $e');
    }
  }
}

/// Reads the board through [client] once [unlock] opened its key; keeps no
/// copy of it on the phone: that one is the app's.
Future<Board?> Function() widgetReader(
  RtdbClient client,
  Future<bool> Function() unlock,
) {
  final snaps = SnapReader(client);
  return () async {
    if (!await unlock()) return null;
    final board = await snaps.read('board');
    return board == null ? null : Board.fromJson(board);
  };
}

/// The app without a screen, started by `Widget.kt` while no app runs: answers
/// the widget with the sign-in and the key the app has.
// coverage:ignore-start
void serveWidget(FirebaseConfig config) {
  WidgetsFlutterBinding.ensureInitialized();
  final auth = RelayAuth(
    config: config,
    googleToken: ({required serverClientId}) async => null,
    store: secureCredentialStore('todoimpl.firebase.credentials'),
  );
  final client = RtdbClient(
    layout: kTodoImplLayout,
    databaseUrl: config.databaseUrl,
    idToken: auth.idToken,
    httpClient: http.Client(),
    sealRequired: true,
  );
  HomeWidget(read: widgetReader(client, E2eGate(client: client).unlock))
      .listen();
}
// coverage:ignore-end
