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

  @override
  Future<void> flush() async {}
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
        read: (_) => throw StateError('offline'),
        moves: () => movesCtrl.stream,
        gap: Duration.zero,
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
        read: (_) async => {
          'agent': {'ok': 5, 'busy': 1, 'failed': 0},
        },
        moves: () => movesCtrl.stream,
        gap: Duration.zero,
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
        read: (_) async {
          if (readFails) throw StateError('offline');
          return {
            'agent': {'ok': 1, 'busy': 0, 'failed': 0},
          };
        },
        moves: () => movesCtrl.stream,
        gap: Duration.zero,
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

  group('kept tokens answers', () {
    late _FakeLocalCopy local;
    late Json answer;

    RtdbUsageRelay relay({ReadNode? read}) => RtdbUsageRelay(
      send: (kind, body) async => RelayOk(answer),
      read: read ?? () async => null,
      moves: () => const Stream.empty(),
      local: local,
    );

    setUp(() {
      local = _FakeLocalCopy();
      answer = {'as_of': 1.0};
    });

    test("a tab's unfiltered answer is kept, others are not", () async {
      final r = relay();
      await r.tokens('/panel/overview', 't.daily.limit=0');
      await r.tokens('/items', 'cwd=a');
      await r.tokens('/session/k', '');
      await r.tokens('/panel/sessions', 't.sessions.limit=50');
      expect(r.kept('/panel/overview', 't.daily.limit=0'), answer);
      expect(r.kept('/items', 'cwd=a'), isNull);
      expect(r.kept('/session/k', ''), isNull);
      expect(r.kept('/panel/sessions', 't.sessions.limit=50'), isNull);
    });

    test('a huge answer is kept cut, and says so', () async {
      answer = {
        'rows': [
          for (var i = 0; i < 400; i++) {'t': 'x' * 1000},
        ],
        '_tables': {
          'rows': {'matched': 400, 'shown': 400},
        },
      };
      final r = relay();
      await r.tokens('/panel/levers', 't.rows.limit=0');
      final kept = r.kept('/panel/levers', 't.rows.limit=0')!;
      expect(kept['rows'], hasLength(kKeptRows));
      expect(kept['_tables'], {
        'rows': {'matched': 400, 'shown': kKeptRows},
      });
    });

    test('freshUsage reads and keeps; a failed read is refused', () async {
      final r = relay(read: (_) async => {'n': 1});
      expect((await r.freshUsage() as RelayOk).data, {'n': 1});
      expect(r.keptUsage(), {'n': 1});
      final off = relay(read: (_) => throw StateError('offline'));
      expect(await off.freshUsage(), isA<RelayFailed>());
      expect(await relay().freshUsage(), isA<RelayFailed>());
    });
  });
}
