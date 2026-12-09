// Copyright 2025 The Tutor Authors. All rights reserved.
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

import 'package:crdt_sync_flutter/crdt_sync_flutter.dart'
    show LoginMirror, LoginMirrorResult;
import 'package:flutter/foundation.dart'
    show TargetPlatform, debugDefaultTargetPlatformOverride;
import 'package:flutter_test/flutter_test.dart';
import 'package:todo_implementer/sync/login_mirror_startup.dart';

void main() {
  group('restoreSyncLogin', () {
    Future<LoginMirrorResult> run({
      required List<LoginMirrorResult> results,
      bool asked = false,
      bool granted = true,
      bool? android,
      bool web = false,
      List<String>? calls,
    }) {
      var i = 0;
      return restoreSyncLogin(
        mirror: () async {
          calls?.add('mirror');
          return results[i++];
        },
        alreadyAsked: () async => asked,
        markAsked: () async => calls?.add('mark'),
        requestAllFilesAccess: () async {
          calls?.add('request');
          return granted;
        },
        isAndroid: android,
        isWeb: web,
      );
    }

    test('does not ask when the mirror works', () async {
      final calls = <String>[];
      final result = await run(
        results: [LoginMirrorResult.synced],
        calls: calls,
      );
      expect(result, LoginMirrorResult.synced);
      expect(calls, ['mirror']);
    });

    test('asks once when unavailable, then retries on a grant', () async {
      final calls = <String>[];
      final result = await run(
        results: [LoginMirrorResult.unavailable, LoginMirrorResult.restored],
        calls: calls,
      );
      expect(result, LoginMirrorResult.restored);
      expect(calls, ['mirror', 'mark', 'request', 'mirror']);
    });

    test('a refusal leaves it unavailable and does not retry', () async {
      final calls = <String>[];
      final result = await run(
        results: [LoginMirrorResult.unavailable],
        granted: false,
        calls: calls,
      );
      expect(result, LoginMirrorResult.unavailable);
      expect(calls, ['mirror', 'mark', 'request']);
    });

    test('never asks a second time', () async {
      final calls = <String>[];
      final result = await run(
        results: [LoginMirrorResult.unavailable],
        asked: true,
        calls: calls,
      );
      expect(result, LoginMirrorResult.unavailable);
      expect(calls, ['mirror']);
    });

    test('never asks off Android', () async {
      final calls = <String>[];
      await run(
        results: [LoginMirrorResult.unavailable],
        android: false,
        calls: calls,
      );
      expect(calls, ['mirror']);
    });

    test(
      'uses defaultTargetPlatform when isAndroid not provided (Android)',
      () async {
        final calls = <String>[];
        // Test the fallback path by not passing isAndroid, which should use
        // defaultTargetPlatform (which defaults to TargetPlatform.android in
        // test environment unless overridden).
        final result = await run(
          results: [LoginMirrorResult.unavailable, LoginMirrorResult.restored],
          granted: true,
          calls: calls,
        );
        expect(result, LoginMirrorResult.restored);
        expect(calls, ['mirror', 'mark', 'request', 'mirror']);
      },
    );

    test('uses defaultTargetPlatform when isAndroid not provided (iOS)', () async {
      final calls = <String>[];
      // Override defaultTargetPlatform to iOS to test the non-Android fallback.
      debugDefaultTargetPlatformOverride = TargetPlatform.iOS;
      try {
        final result = await run(
          results: [LoginMirrorResult.unavailable],
          granted: true,
          calls: calls,
        );
        expect(result, LoginMirrorResult.unavailable);
        // On iOS, it should only call mirror once and not ask for permission
        expect(calls, ['mirror']);
      } finally {
        debugDefaultTargetPlatformOverride = null;
      }
    });

    test('is off in a browser, where dart:io Platform throws', () async {
      final calls = <String>[];
      final result = await restoreSyncLogin(
        mirror: () async {
          calls.add('mirror');
          return LoginMirrorResult.synced;
        },
        isWeb: true,
      );
      expect(result, LoginMirrorResult.disabled);
      expect(calls, isEmpty);
    });

    test('a failure never stops the app starting', () async {
      final result = await restoreSyncLogin(
        mirror: () async => throw StateError('boom'),
      );
      expect(result, LoginMirrorResult.unavailable);
    });
  });

  group('mirror directory', () {
    Future<String?> dirFor(String namespace) async {
      await restoreSyncLogin(
        mirror: () async => LoginMirrorResult.synced,
        isWeb: false,
        namespace: namespace,
      );
      return LoginMirror.directory;
    }

    test('production keeps the shared folder, not off', () async {
      expect(await dirFor(''), '/sdcard/kuhy-sync');
    });

    test('a test slot gets a folder of its own', () async {
      expect(await dirFor('sandbox/slot2'), '/sdcard/kuhy-sync-slot2');
    });

    test('an invalid namespace turns the mirror off', () async {
      expect(await dirFor('prod/../x'), isNull);
    });
  });
}
