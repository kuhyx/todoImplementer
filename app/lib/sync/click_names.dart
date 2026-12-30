/// On the PC page: tells the activity tracker of this PC what each click hit.
/// The tracker sees only where the pointer was, and most buttons here are
/// icons without a word. Of a click that hit no button it tells where that
/// landed: the card or column, the position in it, and the nearest button.
library;

import 'dart:async';
import 'dart:convert';

import 'package:flutter/gestures.dart';
import 'package:flutter/rendering.dart';
import 'package:http/http.dart' as http;
import 'package:todo_implementer/ui/click_place.dart';

final Uri _tracker = Uri.parse('http://127.0.0.1:8816/api/clicked');

/// How far around a button its tooltip or label lies.
const _around = 12;

const _nothing = 'nothing to click';
const _nameless = 'no name';

/// Tells every click on [page] until the returned function is called. Only on
/// a page of this PC: elsewhere there is no tracker to tell.
void Function() tellClicks(Uri page, {http.Client? client}) {
  if (page.host != '127.0.0.1' && page.host != 'localhost') return () {};
  final to = client ?? http.Client();
  void onPointer(PointerEvent event) {
    if (event is! PointerDownEvent) return;
    final under = _under(event.position, event.viewId);
    final label = _hit(under);
    final body = {
      't': DateTime.now().millisecondsSinceEpoch / 1000,
      'label': label,
      if (label == _nothing) 'where': _where(event, under),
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

/// Everything drawn at [at], the innermost first.
List<RenderObject> _under(Offset at, int viewId) {
  final result = HitTestResult();
  RendererBinding.instance.hitTestInView(result, at, viewId);
  return [
    for (final entry in result.path)
      if (entry.target case final RenderObject o) o,
  ];
}

String _hit(
  List<RenderObject> under, {
  bool Function(RenderObject) of = _taps,
}) {
  final at = under.indexWhere(of);
  if (at < 0) return _nothing;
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
  if (size.width * size.height > page.width * page.height / 2) return _nothing;
  return _inside(button) ??
      near.map((p) => _said(p.label)).nonNulls.firstOrNull ??
      _nameless;
}

/// Where a click landed that hit no button.
Map<String, Object> _where(PointerDownEvent event, List<RenderObject> under) {
  final places = under.map(_place).nonNulls;
  final card =
      places.where((p) => p.$2.card != null).firstOrNull ??
      _openIn(under.first);
  final column = places.where((p) => p.$2.column != null).firstOrNull;
  final box = _onPage(
    (card ?? column)?.$1 ?? under.whereType<RenderBox>().last,
  );
  final at = event.position - box.topLeft;
  final near = _nearest(event, under.last);
  return {
    'card': ?card?.$2.card,
    if (card?.$2.open ?? false) 'open': true,
    'column': ?column?.$2.column,
    if (near case (final name, final away)?) ...{'near': name, 'away': away},
    'x': at.dx.round(),
    'y': at.dy.round(),
    'w': box.width.round(),
    'h': box.height.round(),
  };
}

(RenderBox, ClickPlace)? _place(RenderObject o) => switch (o) {
  RenderMetaData(metaData: final ClickPlace place) => (o, place),
  _ => null,
};

/// The open card inside [o]: the strip with the drag handle belongs to the
/// sheet, which is around the card.
(RenderBox, ClickPlace)? _openIn(RenderObject o) {
  final place = _place(o);
  if (place != null && place.$2.open) return place;
  (RenderBox, ClickPlace)? found;
  o.visitChildren((child) => found ??= _openIn(child));
  return found;
}

/// The button nearest to the click and how many pixels away it is. One that
/// is off counts, one that something covers does not.
(String, int)? _nearest(PointerDownEvent event, RenderObject page) {
  final click = event.position;
  final found = <(double, RenderBox, Offset)>[];
  void walk(RenderObject o) {
    if (o is RenderBox && o.hasSize && !o.size.isEmpty && _button(o)) {
      final r = _onPage(o);
      if (r.isFinite) {
        final edge = _into(click, r);
        // a pixel inside: the edge itself belongs to what is next to it
        final inside = r.shortestSide > 2 ? _into(click, r.deflate(1)) : edge;
        found.add(((edge - click).distance, o, inside));
      }
    }
    o.visitChildren(walk);
  }

  walk(page);
  found.sort((a, b) => a.$1.compareTo(b.$1));
  for (final (away, button, point) in found) {
    // a rounded corner takes no click, so the middle counts too
    final there = [point, _onPage(button).center]
        .map((p) => _under(p, event.viewId))
        .where((under) => under.contains(button))
        .firstOrNull;
    if (there == null) continue;
    final name = _hit(there, of: _button);
    if (name != _nothing && name != _nameless) return (name, away.round());
  }
  return null;
}

Rect _onPage(RenderBox o) =>
    MatrixUtils.transformRect(o.getTransformTo(null), Offset.zero & o.size);

Offset _into(Offset p, Rect r) =>
    Offset(p.dx.clamp(r.left, r.right), p.dy.clamp(r.top, r.bottom));

/// Also one that is off now, which has no tap.
bool _button(RenderObject o) =>
    _taps(o) ||
    o is RenderSemanticsAnnotations && (o.properties.button ?? false);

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
