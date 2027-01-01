/// The top of an open card or session: a click anywhere in it closes it
/// (d169c86d-1: 22 clicks went beside the small handle there), and an X
/// stands in its corner. A button under the finger still gets its own click;
/// text that can be selected is no button, so a click on it closes too.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/rendering.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/ui/shade.dart';

/// Puts the strip over [child], in place of Material's drag handle.
class CardTop extends StatefulWidget {
  /// Creates the strip.
  const new({required this.child, super.key});

  /// The sheet.
  final Widget child;

  /// How far down a click closes.
  static const height = 100.0;

  /// A double click on the tile opens the card: its second half is no close.
  static const guard = Duration(milliseconds: 300);

  @override
  State<CardTop> createState() => _CardTopState();
}

class _CardTopState extends State<CardTop> {
  late final Timer _opening;

  @override
  void initState() {
    super.initState();
    _opening = Timer(CardTop.guard, () {});
  }

  @override
  void dispose() {
    _opening.cancel();
    super.dispose();
  }

  /// Where and when a finger went down on text in the strip; the text keeps
  /// each click for itself, so the strip watches the finger.
  PointerDownEvent? _onText;

  void _close() {
    if (!_opening.isActive) unawaited(Navigator.maybePop(context));
  }

  void _down(PointerDownEvent down) {
    _onText = null;
    if (down.localPosition.dy > CardTop.height) return;
    if (down.buttons != kPrimaryButton) return;
    final hit = BoxHitTestResult();
    (context.findRenderObject()! as RenderBox).hitTest(
      hit,
      position: down.localPosition,
    );
    final text = hit.path.any(
      (at) => switch (at.target) {
        RenderEditable(:final readOnly) => readOnly,
        _ => false,
      },
    );
    if (text) _onText = down;
  }

  /// A drag or a long press selects the text, and closes nothing.
  void _up(PointerUpEvent up) {
    final down = _onText;
    _onText = null;
    if (down == null || down.pointer != up.pointer) return;
    if ((up.position - down.position).distance > kTouchSlop) return;
    if (up.timeStamp - down.timeStamp < kLongPressTimeout) _close();
  }

  @override
  Widget build(BuildContext context) {
    final muted = context.shade(AppPalette.mutedOnDark);
    final strip = GestureDetector(
      behavior: HitTestBehavior.opaque,
      excludeFromSemantics: true,
      onTapUp: (tap) {
        if (tap.localPosition.dy <= CardTop.height) _close();
      },
      child: Stack(
        alignment: Alignment.topCenter,
        children: [
          // as wide as the window, however narrow the sheet's own content is
          Container(
            width: double.infinity,
            padding: const EdgeInsets.only(top: kMinInteractiveDimension),
            child: widget.child,
          ),
          Positioned(
            top: (kMinInteractiveDimension - 4) / 2,
            child: SizedBox(
              width: 32,
              child: Divider(height: 4, thickness: 4, color: muted),
            ),
          ),
          Positioned(
            top: 0,
            right: 0,
            child: IconButton(
              key: const Key('sheet-close'),
              tooltip: 'Close',
              onPressed: _close,
              icon: Icon(Icons.close, color: muted),
            ),
          ),
        ],
      ),
    );
    return Listener(onPointerDown: _down, onPointerUp: _up, child: strip);
  }
}
