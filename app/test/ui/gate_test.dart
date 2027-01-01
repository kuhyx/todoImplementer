import 'dart:async';

import 'package:crdt_sync/crdt_sync.dart' show InMemoryCredentialStore;
import 'package:crdt_sync_flutter/crdt_sync_flutter.dart'
    show E2ePassphraseButton;
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:rtdb_relay/rtdb_relay.dart';
import 'package:todo_implementer/config/firebase_config.dart';
import 'package:todo_implementer/shell/app.dart';
import 'package:todo_implementer/shell/shell.dart';
import 'package:todo_implementer/sync/layout.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/services.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/sessions/sessions_page.dart';

import '../support/fakes.dart';
import '../support/gate_fakes.dart';
import '../support/session_fakes.dart';
import '../support/usage_fakes.dart';

Future<void> _pump(WidgetTester tester, AppServices s) async {
  pixel6a(tester);
  await tester.pumpWidget(TodoImplementerApp(services: Future.value(s)));
  await tester.pumpAndSettle();
}

const _offline = RtdbError('network error: GET /e2e');

void main() {
  _passphraseTests();
  testWidgets('an unconfigured build shows the config cue', (tester) async {
    await _pump(
      tester,
      gateServices(
        config: const FirebaseConfig(
          apiKey: '',
          databaseUrl: '',
          syncUid: '',
          serverClientId: '',
        ),
      ),
    );
    expect(find.byKey(const Key('not-configured')), findsOneWidget);
  });

  testWidgets('sign in: cancel and errors show, success opens the board', (
    tester,
  ) async {
    final auth = FakeAuth()..signIn = SignInOutcome.cancelled;
    await _pump(tester, gateServices(auth: auth));
    await tester.tap(find.byKey(const Key('sign-in')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('sign-in-error')), findsOneWidget);
    auth.signIn = StateError('wrong account');
    await tester.tap(find.byKey(const Key('sign-in')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('sign-in-error')), findsOneWidget);
    auth.signIn = SignInOutcome.signedIn;
    await tester.tap(find.byKey(const Key('sign-in')));
    await _settle(tester);
    expect(find.byType(Shell), findsOneWidget);
    expect(find.byType(BoardPage), findsOneWidget);
  });

  testWidgets('the sessions tab opens the sessions page when wired', (
    tester,
  ) async {
    pixel6a(tester);
    await tester.pumpWidget(
      TodoImplementerApp(
        services: Future.value(
          gateServices(auth: FakeAuth()..session = true, sessions: true),
        ),
      ),
    );
    await _settle(tester);
    await tester.tap(find.byKey(const ValueKey('nav-sessions')));
    await _settle(tester);
    expect(find.byType(SessionsPage), findsOneWidget);
  });

  // 460be3e7 (kuhy, 2026-12-07): Board -> Sessions -> Board showed a grey
  // screen. The usage stream is one `async*` stream per gate build; a board
  // page built again listened to it twice ("Stream has already been
  // listened to") and release builds draw that throw as a grey box.
  testWidgets('[460be3e7] board, sessions, board five times keeps the board', (
    tester,
  ) async {
    pixel6a(tester);
    await tester.pumpWidget(
      TodoImplementerApp(
        services: Future.value(
          gateServices(auth: FakeAuth()..session = true, sessions: true),
        ),
      ),
    );
    await _settle(tester);
    final board = tester.state(find.byType(BoardPage));
    for (var i = 0; i < 5; i++) {
      await tester.tap(find.byKey(const ValueKey('nav-sessions')));
      await _settle(tester);
      expect(find.byType(SessionsPage), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('nav-board')));
      await _settle(tester);
      expect(tester.takeException(), isNull);
      expect(find.byType(ErrorWidget), findsNothing);
      expect(find.byType(BoardPage), findsOneWidget);
    }
    // The page is kept, not built again: its filters and scroll survive.
    expect(tester.state(find.byType(BoardPage)), same(board));
  });

  testWidgets('a locked key shows the lock until a retry opens it', (
    tester,
  ) async {
    final gate = FakeGate()..answers.addAll([false, StateError('bad key')]);
    await _pump(
      tester,
      gateServices(auth: FakeAuth()..session = true, gate: gate),
    );
    expect(find.byKey(const Key('unlock-retry')), findsOneWidget);
    await tester.tap(find.byKey(const Key('unlock-retry')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('unlock-retry')), findsOneWidget);
    await tester.tap(find.byKey(const Key('unlock-retry')));
    await _settle(tester);
    expect(find.byType(BoardPage), findsOneWidget);
  });

  testWidgets('[T2605] an unreachable key server still opens the board', (
    tester,
  ) async {
    final gate = FakeGate()..answers.addAll([_offline, _offline, false]);
    pixel6a(tester);
    final s = gateServices(auth: FakeAuth()..session = true, gate: gate);
    await tester.pumpWidget(TodoImplementerApp(services: Future.value(s)));
    await _settle(tester);
    expect(find.byType(BoardPage), findsOneWidget);
    expect(find.byKey(const Key('unlock-retry')), findsNothing);
    await tester.pump(const Duration(seconds: 2));
    await _settle(tester);
    expect(gate.answers, [false]);
    await tester.pump(const Duration(seconds: 5));
    await _settle(tester);
    expect(gate.answers, isEmpty);
    expect(find.byKey(const Key('unlock-retry')), findsOneWidget);
  });

  testWidgets('[T2605] a key server that comes back keeps the board open', (
    tester,
  ) async {
    final gate = FakeGate()..answers.addAll([_offline, true]);
    pixel6a(tester);
    final s = gateServices(auth: FakeAuth()..session = true, gate: gate);
    await tester.pumpWidget(TodoImplementerApp(services: Future.value(s)));
    await _settle(tester);
    await tester.pump(const Duration(seconds: 2));
    await _settle(tester);
    expect(gate.answers, isEmpty);
    expect(find.byType(BoardPage), findsOneWidget);
    expect(find.byKey(const Key('unlock-retry')), findsNothing);
  });

  testWidgets('the sign-in shows its steps while it runs', (tester) async {
    final auth = FakeAuth()
      ..picker = Completer()
      ..firebase = Completer();
    await _pump(tester, gateServices(auth: auth));
    expect(find.byType(LoadProgress), findsNothing);
    await tester.tap(find.byKey(const Key('sign-in')));
    await tester.pump();
    expect(find.text('1/2'), findsOneWidget);
    expect(find.text('Google'), findsOneWidget);
    auth.picker!.complete();
    await _settle(tester);
    expect(find.text('2/2'), findsOneWidget);
    expect(find.text('database'), findsOneWidget);
    auth.firebase!.complete();
    await _settle(tester);
    expect(find.byKey(const Key('sign-in')), findsNothing);
    expect(find.byType(BoardPage), findsOneWidget);
  });

  testWidgets('loaders while services, session and key resolve', (
    tester,
  ) async {
    pixel6a(tester);
    final services = Completer<AppServices>();
    await tester.pumpWidget(TodoImplementerApp(services: services.future));
    expect(find.byType(LoadProgress), findsOneWidget);
    services.complete(gateServices(auth: FakeAuth()..session = true));
    await tester.pump();
    await tester.pump();
    expect(find.byType(LoadProgress), findsWidgets);
    await _settle(tester);
    expect(find.byType(BoardPage), findsOneWidget);
  });
}

/// Pumps the futures through; the board then spins on its loader forever.
Future<void> _settle(WidgetTester tester) async {
  for (var i = 0; i < 5; i++) {
    await tester.pump();
  }
}

void _passphraseTests() {
  testWidgets(
    '[T2042] the lock opens the passphrase dialog under a pl locale',
    (tester) async {
      tester.platformDispatcher.localesTestValue = const [Locale('pl', 'PL')];
      addTearDown(tester.platformDispatcher.clearLocalesTestValue);
      final gate = FakeGate()..answers.add(false);
      await _pump(
        tester,
        gateServices(auth: FakeAuth()..session = true, gate: gate),
      );
      await tester.tap(find.byType(E2ePassphraseButton));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      // The dialog is a material_ui widget; its field is a widgets-layer EditableText.
      expect(find.byType(EditableText), findsOneWidget);
    },
  );
}
