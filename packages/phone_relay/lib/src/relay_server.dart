/// The library's request server with the guards of the board.
library;

import 'dart:async';

import 'package:phone_relay/src/guards.dart';
import 'package:phone_relay/src/tree_diff.dart';
import 'package:rtdb_relay_dart/rtdb_relay_pc.dart';

/// Between two looks for a result that the database did not take.
const kRescan = Duration(minutes: 1);

/// Serves the kinds of a table behind the [guards].
class RelayServer extends RequestServer {
  /// Serves [table] as [worker].
  new(
    RtdbClient db,
    String worker,
    Map<String, RelayHandler> table,
    this.guards, {
    this.rescan = kRescan,
    super.log,
  }) : super(db, worker, {
         for (final MapEntry(:key, :value) in table.entries)
           key: guards.around(key, value),
       });

  /// Before and after each handler.
  final Guards guards;

  /// Dispatches the tree again so often.
  final Duration rescan;

  Json _tree = const {};

  @override
  Json bodyFor(String rid, Json req) => guards.bodyFor(rid, req);

  @override
  Json resultFor(String rid, Json result) => guards.resultFor(rid, result);

  @override
  void dispatch(Json tree) => super.dispatch(_tree = tree);

  @override
  Future<void> run() async {
    final timer = Timer.periodic(rescan, (_) => dispatch(_tree));
    try {
      await super.run();
    } finally {
      timer.cancel();
    }
  }
}
