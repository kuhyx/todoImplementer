import 'package:flutter/foundation.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:google_account_token/google_account_token.dart'
    show kGoogleAccountTokenChannel;
import 'package:rtdb_relay/rtdb_relay.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/config/firebase_config.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/offline_relay.dart';
import 'package:todo_implementer/sync/rtdb_board_relay.dart';
import 'package:todo_implementer/sync/usage_relay.dart';
import 'package:todo_implementer/sync/services.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('device id: made once per install, then reused', () async {
    SharedPreferences.setMockInitialValues({});
    final first = await deviceId();
    expect(first, matches(RegExp(r'^[0-9a-f-]{36}$')));
    expect(await deviceId(), first);
  });

  test('open wires auth, a sealed client gate and the relay', () async {
    SharedPreferences.setMockInitialValues({'todoimpl.device_id': 'd1'});
    const config = FirebaseConfig(
      apiKey: 'k',
      databaseUrl: 'https://db.example',
      syncUid: 'u',
      serverClientId: 'w',
    );
    final s = await AppServices.open(config);
    expect(s.config.isComplete, isTrue);
    expect(s.gate!.locked, isTrue);
    expect(((s.relay as OfflineRelay).inner as RtdbBoardRelay).dev, 'd1');
    expect(
      ((s.relay as OfflineRelay).inner as RtdbBoardRelay).moves(),
      isA<Stream<int>>(),
    );
    final usage = s.usage! as RtdbUsageRelay;
    expect(usage.moves(), isA<Stream<int>>());
    await expectLater(
      usage.read().timeout(const Duration(seconds: 5)),
      throwsA(anything),
    );
    expect(s.auth!.config, config);
    expect(s.sessions, isNotNull);
    expect(s.home, isNotNull, reason: 'the widget has its board from here');
    expect(s.lastTab!.page, isNull);
    expect(
      ((s.relay as OfflineRelay).inner as RtdbBoardRelay).moves(),
      isA<Stream<int>>(),
    );
    expect(FirebaseConfig.compiled, isA<FirebaseConfig>());
  });

  test('the Google token ends the first sign-in step', () async {
    debugDefaultTargetPlatformOverride = TargetPlatform.android;
    final messenger =
        TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          ..setMockMethodCallHandler(
            kGoogleAccountTokenChannel,
            (_) async => 'jwt',
          );
    addTearDown(() {
      debugDefaultTargetPlatformOverride = null;
      messenger.setMockMethodCallHandler(kGoogleAccountTokenChannel, null);
    });
    SharedPreferences.setMockInitialValues({'todoimpl.device_id': 'd1'});
    final s = await AppServices.open(
      const FirebaseConfig(
        apiKey: 'k',
        databaseUrl: 'https://db.example',
        syncUid: 'u',
        serverClientId: 'w',
      ),
    );
    final load = LoadSteps(last: const []);
    final track = load.track(Steps.googleSignIn);
    expect(load.words, 'Waiting for Google');
    await track.run(() => s.auth!.googleToken(serverClientId: 'w'));
    expect(load.words, 'Signing in to the database');
    expect((load.number, load.total), (2, 2));
  });

  test('[T2310] the production relay really watches rev for merges', () async {
    SharedPreferences.setMockInitialValues({'todoimpl.device_id': 'd1'});
    const config = FirebaseConfig(
      apiKey: 'k',
      databaseUrl: 'https://db.example',
      syncUid: 'u',
      serverClientId: 'w',
    );
    final relay =
        ((await AppServices.open(config)).relay as OfflineRelay).inner
            as RtdbBoardRelay;
    // The unwired default ends at once with no event, so merges never
    // refreshed; the real rev watcher stays open.
    var ended = false;
    final sub = relay
        .revOf('merges')
        .listen((_) {}, onError: (_) {}, onDone: () => ended = true);
    await pumpEventQueue();
    expect(ended, isFalse);
    await sub.cancel();
  });
}
