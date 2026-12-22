/// What the PC page's mouse and keyboard need over a phone's touch: the wheel
/// (or a drag) turns a sideways pager, Ctrl+Enter sends.
library;

import 'dart:async';

import 'package:flutter/gestures.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

const _turn = Duration(milliseconds: 200);

/// Lets a mouse turn the pages of the one sideways pager in [child]: a wheel
/// step is a page, a drag is a swipe.
class MousePager extends StatefulWidget {
  /// Wraps [child].
  const new({required this.child, super.key});

  /// Holds the pager (a `FitGrid` or a `PageView`).
  final Widget child;

  @override
  State<MousePager> createState() => _MousePagerState();
}

class _MousePagerState extends State<MousePager> {
  bool _turning = false;

  /// The pager's position; the grid of design_system keeps its controller.
  ScrollPosition? _pager() {
    ScrollPosition? found;
    void visit(Element e) {
      if (found != null) return;
      if (e is StatefulElement && e.state is ScrollableState) {
        final state = e.state as ScrollableState;
        if (state.axisDirection == AxisDirection.right) {
          found = state.position;
          return;
        }
      }
      e.visitChildren(visit);
    }

    context.visitChildElements(visit);
    return found;
  }

  Future<void> _wheel(double dy) async {
    final at = _pager();
    if (at == null || _turning) return;
    final width = at.viewportDimension;
    final next = ((at.pixels / width).round() + dy.sign) * width;
    final to = next.clamp(at.minScrollExtent, at.maxScrollExtent);
    if (to == at.pixels) return;
    _turning = true;
    await at.animateTo(to, duration: _turn, curve: Curves.easeOut);
    _turning = false;
  }

  void _signal(PointerSignalEvent event) {
    if (event is! PointerScrollEvent) return;
    final by = event.scrollDelta;
    if (by.dy == 0 || by.dx.abs() > by.dy.abs()) return; // a sideways swipe
    // The innermost scrollable that wants the event gets it: a list inside a
    // page still scrolls.
    GestureBinding.instance.pointerSignalResolver.register(
      event,
      (_) => unawaited(_wheel(by.dy)),
    );
  }

  @override
  Widget build(BuildContext context) => Listener(
    onPointerSignal: _signal,
    child: ScrollConfiguration(
      behavior: ScrollConfiguration.of(context).copyWith(
        dragDevices: {
          ...ScrollConfiguration.of(context).dragDevices,
          PointerDeviceKind.mouse,
        },
      ),
      child: widget.child,
    ),
  );
}

/// Ctrl+Enter (or Cmd+Enter) in a field of [child] runs [onSend], once until
/// it ended; null does nothing.
class CtrlEnter extends StatefulWidget {
  /// Wraps [child].
  const new({required this.onSend, required this.child, super.key});

  /// The send button's action, null while it is off.
  final FutureOr<void> Function()? onSend;

  /// Holds the field.
  final Widget child;

  @override
  State<CtrlEnter> createState() => _CtrlEnterState();
}

class _CtrlEnterState extends State<CtrlEnter> {
  bool _busy = false;

  Future<void> _send() async {
    final send = widget.onSend;
    if (send == null || _busy) return;
    _busy = true;
    try {
      await send();
    } finally {
      _busy = false;
    }
  }

  @override
  Widget build(BuildContext context) => CallbackShortcuts(
    bindings: {
      for (final enter in const [
        LogicalKeyboardKey.enter,
        LogicalKeyboardKey.numpadEnter,
      ]) ...{
        SingleActivator(enter, control: true): _send,
        SingleActivator(enter, meta: true): _send,
      },
    },
    child: widget.child,
  );
}
