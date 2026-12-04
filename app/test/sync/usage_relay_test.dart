import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/local_copy.dart';
import 'package:todo_implementer/sync/usage_relay.dart';

class _FakeLocalCopy implements LocalCopy {
  final Map<String, Json> _store = {};

  @override
  Json? board() => null;

  @override
  Future<void> saveBoard(Json node) async {}

  @override
  Json? detail(String card) => null;

  @override
  int? stamp(String card) => null;

  @override
  Future<void> saveDetail(String card, Json data, {int? stamp}) async {}

  @override
  List<Json> outbox() => const [];

  @override
  Future<void> saveOutbox(List<Json> items) async {}

  @override
  Json? snapshot(String name) => _store['snap.$name'];

  @override
  Future<void> saveSnapshot(String name, Json node) async =>
      _store['snap.$name'] = node;
}

void main() {
  group('RtdbUsageRelay', () {
    late _FakeLocalCopy local;
    late StreamController<int> movesCtrl;

    Future<RelayOutcome> fakeSend(String kind, Json body) =>
        Future.value(RelayOk({}));

    setUp(() {
      local = _FakeLocalCopy();
      movesCtrl = StreamController<int>.broadcast();
    });

    tearDown(() {
      unawaited(movesCtrl.close());
    });

    test('kept snapshot is emitted first when network fails', () async {
      local.saveSnapshot('usage', {
        'agent': {'ok': 2, 'busy': 0, 'failed': 1},
      });

      final relay = RtdbUsageRelay(
        send: fakeSend,
        read: () => throw StateError('offline'),
        moves: () => movesCtrl.stream,
        local: local,
      );

      final got = <Json>[];
      final sub = relay.usage().listen(got.add);

      await pumpEventQueue();
      await pumpEventQueue();
      await pumpEventQueue();

      expect(got, hasLength(1));
      expect(got.first, {
        'agent': {'ok': 2, 'busy': 0, 'failed': 1},
      });
      unawaited(sub.cancel());
    });

    test('successful read is saved to local copy', () async {
      final relay = RtdbUsageRelay(
        send: fakeSend,
        read: () async => {
          'agent': {'ok': 5, 'busy': 1, 'failed': 0},
        },
        moves: () => movesCtrl.stream,
        local: local,
      );

      final got = <Json>[];
      final sub = relay.usage().listen(got.add);

      await pumpEventQueue();
      await pumpEventQueue();
      await pumpEventQueue();

      expect(got, hasLength(1));
      expect(local.snapshot('usage'), isNotNull);
      expect(local.snapshot('usage'), {
        'agent': {'ok': 5, 'busy': 1, 'failed': 0},
      });
      unawaited(sub.cancel());
    });

    test('throwing read does not end the stream', () async {
      var readFails = true;
      final relay = RtdbUsageRelay(
        send: fakeSend,
        read: () async {
          if (readFails) throw StateError('offline');
          return {
            'agent': {'ok': 1, 'busy': 0, 'failed': 0},
          };
        },
        moves: () => movesCtrl.stream,
        local: local,
      );

      final got = <Json>[];
      final sub = relay.usage().listen(got.add);

      // First fetch fails; stream stays alive
      await pumpEventQueue();
      await pumpEventQueue();
      await pumpEventQueue();
      expect(got, isEmpty);

      // Now the read succeeds on the next moves event
      readFails = false;
      movesCtrl.add(1);
      await pumpEventQueue();
      await pumpEventQueue();
      await pumpEventQueue();

      expect(got, hasLength(1));
      expect(got.first, {
        'agent': {'ok': 1, 'busy': 0, 'failed': 0},
      });
      unawaited(sub.cancel());
    });
  });
}
