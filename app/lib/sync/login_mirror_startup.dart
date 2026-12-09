// Copyright 2025 The Tutor Authors. All rights reserved.
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

/// Restores the sync login from `/sdcard/kuhy-sync/login.json` at startup.
///
/// The Keystore dies with an uninstall, taking the Firebase session and the
/// E2E passphrase with it. crdt_sync_flutter mirrors both to a file on shared
/// storage; reading it back needs "All files access" on Android 11+, which no
/// fresh install has. So the first launch that finds the mirror unavailable
/// sends the user to that Settings page, once, and retries when they return.
library;

import 'package:crdt_sync/crdt_sync.dart'
    show checkSyncNamespace, syncNamespace;
import 'package:crdt_sync_flutter/crdt_sync_flutter.dart'
    show LoginMirror, LoginMirrorResult, syncLoginMirror;
import 'package:flutter/foundation.dart'
    show TargetPlatform, defaultTargetPlatform, kIsWeb;
import 'package:permission_handler/permission_handler.dart';
import 'package:shared_preferences/shared_preferences.dart'
    show SharedPreferences;

/// SharedPreferences flag: the all-files-access prompt was already shown.
///
/// Set before the prompt opens, so a user who declines is not nagged on every
/// launch. The grant stays reachable from Settings → All files access.
const _kAskedKey = 'sync_login_mirror_asked';

/// The mirror directory for sync [namespace]: null (keep the package's shared
/// `/sdcard/kuhy-sync`) for the production build, `/sdcard/kuhy-sync-<slot>`
/// for `sandbox/<slot>` so a test slot never reads or clears kuhy's real
/// login. An invalid namespace gives [_off]: no mirror rather than kuhy's file.
String? _mirrorDirectoryFor(String namespace) {
  try {
    final ns = checkSyncNamespace(namespace);
    return ns.isEmpty ? _shared : '$_shared-${ns.split('/').last}';
  } on Object {
    return _off;
  }
}

const _shared = '/sdcard/kuhy-sync';
const _off = '';

/// Points the global `LoginMirror.directory` at this build's folder.
///
/// Must run before any `syncLoginMirror()` call.
void _applyMirrorNamespace(String namespace) {
  final dir = _mirrorDirectoryFor(namespace);
  LoginMirror.directory = dir == _off ? null : dir;
}

/// Restores the sync login from external storage if available.
///
/// Returns the [LoginMirrorResult] so callers can log/diagnose. Never throws.
///
/// [mirror] allows tests to inject a fake. [alreadyAsked], [markAsked],
/// [requestAllFilesAccess], [isAndroid], [isWeb], and [namespace] allow
/// testing the control flow without hitting platform channels.
Future<LoginMirrorResult> restoreSyncLogin({
  Future<LoginMirrorResult> Function()? mirror,
  Future<bool> Function()? alreadyAsked,
  Future<void> Function()? markAsked,
  Future<bool> Function()? requestAllFilesAccess,
  bool? isAndroid,
  bool? isWeb,
  String? namespace,
}) async {
  // The package's default directory reads dart:io's Platform, which throws in
  // a browser. Setting it first means the initializer never runs there.
  if (isWeb ?? kIsWeb) {
    LoginMirror.directory = null;
    return LoginMirrorResult.disabled;
  }
  try {
    _applyMirrorNamespace(namespace ?? syncNamespace);
    final first = await (mirror ?? syncLoginMirror)();
    if (first != LoginMirrorResult.unavailable) return first;
    final android =
        isAndroid ?? (defaultTargetPlatform == TargetPlatform.android);
    if (!android) return first;
    if (await (alreadyAsked ?? _alreadyAsked)()) return first;
    await (markAsked ?? _markAsked)();
    final granted = await (requestAllFilesAccess ?? _requestAllFilesAccess)();
    return granted ? await (mirror ?? syncLoginMirror)() : first;
  } on Object {
    return LoginMirrorResult.unavailable;
  }
}

// coverage:ignore-start
Future<bool> _alreadyAsked() async =>
    (await SharedPreferences.getInstance()).getBool(_kAskedKey) ?? false;

Future<void> _markAsked() async {
  await (await SharedPreferences.getInstance()).setBool(_kAskedKey, true);
}

Future<bool> _requestAllFilesAccess() async =>
    (await Permission.manageExternalStorage.request()).isGranted;
// coverage:ignore-end
