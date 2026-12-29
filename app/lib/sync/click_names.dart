/// On the PC page: tells the activity tracker of this PC what each click hit.
/// The tracker sees only where the pointer was, and most buttons here are
/// icons without a word.
library;

import 'dart:async';
import 'dart:convert';

import 'package:flutter/gestures.dart';
import 'package:flutter/rendering.dart';
import 'package:http/http.dart' as http;

final Uri _tracker = Uri.parse('http://127.0.0.1:8816/api/clicked');

/// How far around a button its tooltip or label lies.
const _around = 12;

/// Tells every click on [page] until the returned function is called. Only on
/// a page of this PC: elsewhere there is no tracker to tell.
void Function() tellClicks(Uri page, {http.Client? client}) {
  if (page.host != '127.0.0.1' && page.host != 'localhost') return () {};
  final to = client ?? http.Client();
  void onPointer(PointerEvent event) {
    if (event is! PointerDownEvent) return;
    final body = {
      't': DateTime.now().millisecondsSinceEpoch / 1000,
      'label': _hit(event),
    };
    // No tracker, no name; the board works on.
    unawaited(
      to
          .post(_tracker, body: jsonEncode(body))
          .then<void>((_) {}, onError: (_) {}),
    );
  }

  final router = GestureBinding.instance.pointerRouter
    ..addGlobalRoute(onPointer);
  return () => router.removeGlobalRoute(onPointer);
}

String _hit(PointerDownEvent event) {
  final result = HitTestResult();
  RendererBinding.instance.hitTestInView(result, event.position, event.viewId);
  final under = [
    for (final entry in result.path)
      if (entry.target case final RenderObject o) o,
  ];
  final at = under.indexWhere(_taps);
  if (at < 0) return 'nothing to click';
  final button = under[at];
  final near = under
      .skip(at)
      .take(_around)
      .whereType<RenderSemanticsAnnotations>()
      .map((o) => o.properties);
  final tip = near.map((p) => _said(p.tooltip)).nonNulls.firstOrNull;
  if (tip != null) return tip;
  final page = under.whereType<RenderBox>().last.size;
  final size = button.semanticBounds.size;
  if (size.width * size.height > page.width * page.height / 2)
    return 'nothing to click';
  return _inside(button) ??
      near.map((p) => _said(p.label)).nonNulls.firstOrNull ??
      'no name';
}

bool _taps(RenderObject o) => switch (o) {
  RenderSemanticsGestureHandler(:final onTap) => onTap != null,
  RenderSemanticsAnnotations(:final properties) => properties.onTap != null,
  _ => false,
};

/// The first name inside a button; of a text field never what it holds.
String? _inside(RenderObject o) {
  if (o is RenderEditable) return 'text field';
  final own = switch (o) {
    RenderSemanticsAnnotations(:final properties) =>
      _said(properties.tooltip) ?? _said(properties.label),
    RenderParagraph(:final text) => _said(
      text.toPlainText(includePlaceholders: false),
    ),
    _ => null,
  };
  if (own != null) return own;
  String? found;
  o.visitChildrenForSemantics((child) => found ??= _inside(child));
  return found;
}

/// Without the glyphs of icon fonts, which are letters to a paragraph.
String? _said(String? words) {
  final said =
      words
          ?.replaceAll(
            RegExp('[\u{e000}-\u{f8ff}\u{f0000}-\u{10ffff}]', unicode: true),
            '',
          )
          .trim() ??
      '';
  return said.isEmpty ? null : said;
}
