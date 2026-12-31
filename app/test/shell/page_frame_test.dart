import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/shell/app.dart';
import 'package:todo_implementer/shell/page_frame.dart';
import 'package:todo_implementer/sync/http_relay.dart';
import 'package:todo_implementer/sync/page_env_base.dart';
import 'package:todo_implementer/sync/services.dart';
import 'package:todo_implementer/ui/gateway/gateway_page.dart';
import 'package:todo_implementer/ui/issues/issues_page.dart';
import 'package:todo_implementer/ui/track/track_page.dart';

import '../support/fakes.dart';

const _json = {'content-type': 'application/json; charset=utf-8'};
const _page = PageEnv(csrf: 't', build: 'b1', hash: 'task=c1');

void main() {
  testWidgets('the served page skips sign-in and opens its hash card', (
    tester,
  ) async {
    final client = MockClient((r) async {
      final body = switch (r.url.path) {
        '/api/board' => boardJson([card('c1')]),
        _ => <String, dynamic>{},
      };
      return http.Response(jsonEncode(body), 200, headers: _json);
    });
    await tester.pumpWidget(
      TodoImplementerApp(
        services: Future.value(
          AppServices.page(
            _page,
            client: client,
            base: Uri.parse('http://127.0.0.1:8786/'),
          ),
        ),
      ),
    );
    for (var i = 0; i < 6; i++) {
      await tester.pump(const Duration(milliseconds: 200));
    }
    expect(find.byKey(const Key('sign-in')), findsNothing);
    expect(find.byType(BottomSheet), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 20));
  });

  for (final (path, hash, page) in const [
    ('/issues', 'task=c1', IssuesPage),
    ('/gateway', '', GatewayPage),
    ('/', 'umbrella=c1', TrackPage),
  ]) {
    testWidgets('$path#$hash opens $page over the shell', (tester) async {
      final client = MockClient((r) async {
        final body = switch (r.url.path) {
          '/api/board' => boardJson([card('c1')]),
          _ => <String, dynamic>{},
        };
        return http.Response(jsonEncode(body), 200, headers: _json);
      });
      await tester.pumpWidget(
        TodoImplementerApp(
          services: Future.value(
            AppServices.page(
              PageEnv(csrf: 't', build: 'b1', path: path, hash: hash),
              client: client,
              base: Uri.parse('http://127.0.0.1:8786/'),
            ),
          ),
        ),
      );
      for (var i = 0; i < 6; i++) {
        await tester.pump(const Duration(milliseconds: 200));
      }
      expect(find.byType(page), findsOneWidget);
      expect(find.byType(BottomSheet), findsNothing);
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 20));
    });
  }

  testWidgets('the gateway button opens the panel', (tester) async {
    await tester.pumpWidget(
      TodoImplementerApp(
        services: Future.value(
          AppServices.page(
            const PageEnv(csrf: 't', build: 'b1'),
            client: MockClient(
              (r) async => http.Response(
                jsonEncode(
                  r.url.path == '/api/board' ? boardJson([card('c1')]) : {},
                ),
                200,
                headers: _json,
              ),
            ),
            base: Uri.parse('http://127.0.0.1:8786/'),
          ),
        ),
      ),
    );
    for (var i = 0; i < 6; i++) {
      await tester.pump(const Duration(milliseconds: 200));
    }
    await tester.tap(find.byKey(const Key('status')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('gateway')));
    await tester.pump();
    await tester.pump(const Duration(seconds: 1));
    expect(find.byType(GatewayPage), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 20));
  });

  testWidgets('a new build reloads, but not while he types', (tester) async {
    var build = 'b1';
    var reloads = 0;
    var gets = 0;
    var up = true;
    final relay = HttpRelay(
      client: MockClient((_) async {
        if (!up) throw http.ClientException('refused');
        return http.Response('{"build":"$build"}', 200, headers: _json);
      }),
      base: Uri.parse('http://127.0.0.1:8786/'),
      csrf: 't',
    );
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: PageFrame(
            page: _page,
            relay: relay,
            reload: () => reloads++,
            renew: () async => gets++,
            renewed: () => false,
            child: const TextField(),
          ),
        ),
      ),
    );
    await tester.pump(kVersionPoll);
    expect(reloads, 0);
    build = 'b2';
    await tester.tap(find.byType(TextField));
    await tester.pump();
    await tester.pump(kVersionPoll);
    expect((gets, reloads), (1, 0)); // the files come while he types
    FocusManager.instance.primaryFocus?.unfocus();
    await tester.pump();
    await tester.pump(kVersionPoll);
    expect((gets, reloads), (1, 1));
    relay.online.value = up = false;
    await tester.pump();
    expect(find.byKey(const Key('server-offline')), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('an app the browser held makes way for the new one', (
    tester,
  ) async {
    var there = false;
    var reloads = 0;
    await tester.pumpWidget(
      MaterialApp(
        home: PageFrame(
          page: _page,
          relay: HttpRelay(
            client: MockClient((_) async => http.Response('{}', 200)),
            base: Uri.parse('http://127.0.0.1:8786/'),
            csrf: 't',
          ),
          reload: () => reloads++,
          renewed: () => there,
          child: const SizedBox(),
        ),
      ),
    );
    await tester.pump(kVersionLook);
    expect(reloads, 0);
    there = true;
    await tester.pump(kVersionLook);
    expect(reloads, 1);
    await tester.pumpWidget(const SizedBox());
  });
}
