/// The passes a usage view is loaded in: the kept copy, a first page, then
/// the live answer (DOCS-page-load.md, "Statistics").
library;

import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/usage_relay.dart';

/// Where one pass reads from.
enum Phase {
  /// Only what was kept on this device; no request.
  kept,

  /// Live, every table cut to its first [kKeptRows] rows.
  firstPage,

  /// Live and whole.
  live,
}

/// A [UsageRelay] of one [phase], noting how old its answers are.
class PhaseRelay implements UsageRelay {
  /// Wraps [inner].
  new(this.inner, this.phase);

  /// The link to the PC.
  final UsageRelay inner;

  /// Where this pass reads from.
  final Phase phase;

  /// The oldest `as_of` (epoch seconds) of the answers so far.
  double? asOf;

  /// Whether the PC said an answer is being rebuilt.
  bool stale = false;

  RelayOutcome _note(RelayOutcome out) {
    if (out case RelayOk(:final data)) {
      final at = data['as_of'];
      final old = asOf;
      if (at is num && (old == null || at < old)) asOf = at.toDouble();
      if (data['stale'] == true) stale = true;
    }
    return out;
  }

  static RelayOutcome _of(Json? data) => data == null
      ? const RelayFailed(code: 'offline', error: 'not kept', retry: true)
      : RelayOk(data);

  @override
  Future<RelayOutcome> tokens(String path, String query) async =>
      _note(switch (phase) {
        Phase.kept => _of(inner.kept(path, query)),
        Phase.firstPage => await inner.tokens(
          path,
          query.replaceAll('.limit=0', '.limit=$kKeptRows'),
        ),
        Phase.live => await inner.tokens(path, query),
      });

  @override
  Future<RelayOutcome> freshUsage() async =>
      phase == Phase.kept ? _of(inner.keptUsage()) : await inner.freshUsage();

  @override
  Stream<Json> usage() => inner.usage();

  @override
  Json? kept(String path, String query) => inner.kept(path, query);

  @override
  Json? keptUsage() => inner.keptUsage();
}
