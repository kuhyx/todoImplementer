/// Shared fixture and gestures for the sheet tests.
library;

import 'dart:convert';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';

import 'fakes.dart';

// A 1x1 transparent PNG.
const tinyPng =
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=';

final downScroll = find.byWidgetPredicate(
  (w) => w is Scrollable && w.axisDirection == AxisDirection.down,
);

Future<void> seek(WidgetTester tester, Finder f, [double d = 200]) =>
    tester.scrollUntilVisible(f, d, scrollable: downScroll.first);

Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 4; i++) {
    await tester.pump(const Duration(milliseconds: 250));
  }
}

/// Brings [f] on screen, then taps (or long-presses) it.
Future<void> hit(WidgetTester tester, Finder f, {bool long = false}) async {
  // A pinned control (the note box, T2339) is already on screen; ensureVisible
  // would page the tab view sideways to align it.
  if (f.hitTestable().evaluate().isEmpty) await tester.ensureVisible(f);
  await settle(tester);
  await (long ? tester.longPress(f) : tester.tap(f));
  await settle(tester);
}

List<String> kinds(FakeRelay r) => [for (final (k, _) in r.sent) k];
