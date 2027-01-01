/// Sign-in, passphrase gate and services of the shell, for tests.
library;

import 'dart:async';

import 'package:crdt_sync/crdt_sync.dart' show InMemoryCredentialStore;
import 'package:crdt_sync_flutter/crdt_sync_flutter.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:rtdb_relay/rtdb_relay.dart';
import 'package:todo_implementer/config/firebase_config.dart';
import 'package:todo_implementer/sync/layout.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/services.dart';

import 'fakes.dart';
import 'session_fakes.dart';
import 'usage_fakes.dart';

/// A configured build.
const gateConfig = FirebaseConfig(
  apiKey: 'k',
  databaseUrl: 'https://db.example',
  syncUid: 'u',
  serverClientId: 'w',
);

/// Sign-in whose outcome a test sets.
class FakeAuth extends RelayAuth {
  new()
    : super(
        config: gateConfig,
        googleToken: ({required serverClientId}) async => null,
        store: InMemoryCredentialStore(),
      );

  bool session = false;
  Object? signIn = SignInOutcome.signedIn;

  /// Holds Google's picker, then Firebase's answer, when set.
  Completer<void>? picker;
  Completer<void>? firebase;

  @override
  Future<bool> hasSession() async => session;

  @override
  Future<SignInOutcome> signInWithGoogle({
    Future<String?> Function()? tokenFetcher,
  }) async {
    await picker?.future;
    LoadTrack.current?.at(LoadStep.exchange); // as AppServices.open does
    await firebase?.future;
    final s = signIn;
    if (s is SignInOutcome) {
      if (s == SignInOutcome.signedIn) session = true;
      return s;
    }
    throw s!;
  }
}

/// A passphrase gate whose answers a test queues.
class FakeGate extends E2eGate {
  new()
    : super(
        client: RtdbClient(
          layout: kTodoImplLayout,
          databaseUrl: 'https://db.example',
          idToken: () async => 't',
          httpClient: MockClient((_) async => http.Response('null', 200)),
        ),
      );

  final List<Object> answers = [];

  @override
  String get reason => 'locked';

  /// Locked until an unlock answers true.
  bool opened = false;

  @override
  bool get locked => !opened;

  @override
  Future<bool> unlock() async {
    final a = answers.isEmpty ? true : answers.removeAt(0);
    if (a is bool) return opened = a;
    throw a;
  }
}

/// The shell's services over the fakes.
AppServices gateServices({
  FirebaseConfig config = gateConfig,
  FakeAuth? auth,
  FakeGate? gate,
  bool sessions = false,
}) => AppServices(
  config: config,
  auth: auth ?? FakeAuth(),
  gate: gate ?? FakeGate(),
  relay: FakeRelay(),
  sessions: sessions ? FakeSessionsFeed().feed : null,
  usage: FakeUsageRelay(),
);
