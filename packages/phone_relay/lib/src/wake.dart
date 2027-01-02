/// Wakes the app of the phone through the app-store of kuhy
/// (`DOCS-native-app-relay-wake.md`, "Notifications").
///
/// App-store holds one stream on `wake/v1`, for all of his apps. Each app has
/// one node there, written in clear. It is a state and no queue: a phone that
/// was away gets the last one. So a correction that takes the place of news
/// still names that news, and the phone rings for news it has not seen.
library;

import 'package:phone_relay/src/packs.dart';
import 'package:phone_relay/src/tree_diff.dart';
import 'package:rtdb_relay_dart/rtdb_relay_pc.dart';

/// The node of the app.
const kWakeNode = 'wake/v1/com-kuhy-todo_implementer';

/// Writes the node; each write is one event.
class Waker {
  /// Writes with [_db].
  new(this._db);

  final RtdbClient _db;
  String? _news; // The `at` of the last ping that was news.

  /// Sends [data]; a [quiet] one only corrects what the phone shows.
  Future<void> send(Map<String, String> data, {bool quiet = false}) async {
    final at = data['at']!;
    // Kept also when the write fails: the next correction brings the news.
    final news = _news = quiet ? _news ?? await _lastNews() : at;
    await _db.put(kWakeNode, {
      'id': '$at-${randomHex(4)}',
      'at': int.parse(at),
      'data': {...data, 'quiet': quiet ? '1' : '0', 'news': news},
    });
  }

  /// Also news that an earlier worker sent; empty when there was none.
  Future<String> _lastNews() async => switch (await _db.get(kWakeNode)) {
    {'data': final Json data} => switch (data['news']) {
      final String news => news,
      _ => '',
    },
    _ => '',
  };
}
