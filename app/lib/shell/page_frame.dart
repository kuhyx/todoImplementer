/// Around the shell on the PC page: loads the page again when the server
/// runs another build and the browser has its files, and shows a glyph while
/// the server does not answer.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/http_calls.dart';
import 'package:todo_implementer/sync/http_relay.dart';
import 'package:todo_implementer/sync/page_env.dart';
import 'package:todo_implementer/ui/shade.dart';

/// How often the page looks which build answered its last read; it asks
/// `/version` itself only when it read nothing for a while (a hidden tab).
const kVersionLook = Duration(seconds: 5);

/// How often it asks then.
const kVersionPoll = Duration(seconds: 60);

/// The frame of a served page.
class PageFrame extends StatefulWidget {
  /// Creates the frame.
  const new({
    required this.page,
    required this.relay,
    required this.child,
    this.reload = reloadPage,
    this.renew = renewPage,
    this.renewed = pageRenewed,
    super.key,
  });

  /// The serving page.
  final PageEnv page;

  /// The link to its server.
  final HttpRelay relay;

  /// The shell.
  final Widget child;

  /// Loads the page again.
  final VoidCallback reload;

  /// Gets the new build's files ahead of the reload.
  final Future<void> Function() renew;

  /// Whether a newer app than the running one is in the browser already.
  final bool Function() renewed;

  @override
  State<PageFrame> createState() => _PageFrameState();
}

class _PageFrameState extends State<PageFrame> {
  late final Timer _timer;
  int _heard = 0; // the relay's reads when one last came in
  Duration _silent = Duration.zero;
  String _got = ''; // the build whose files the browser has
  bool _getting = false;

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(kVersionLook, (_) => _check());
  }

  @override
  void dispose() {
    _timer.cancel();
    super.dispose();
  }

  /// A reload drops what is being typed and any open sheet, so it waits
  /// until no text field has the focus and no sheet covers the shell.
  bool get _busy {
    final focus = FocusManager.instance.primaryFocus?.context;
    return focus?.findAncestorWidgetOfExactType<EditableText>() != null ||
        !(ModalRoute.of(context)?.isCurrent ?? true);
  }

  Future<void> _check() async {
    if (widget.renewed() && !_busy) return widget.reload();
    var build = widget.relay.build.value;
    if (widget.relay.heard != _heard) {
      _heard = widget.relay.heard;
      _silent = Duration.zero;
    } else if ((_silent += kVersionLook) >= kVersionPoll) {
      _silent = Duration.zero;
      final out = await widget.relay.request(const HttpCall.read('/version'));
      if (!mounted || out is! RelayOk) return;
      build = str(out.data, 'build');
    }
    if (build.isEmpty || widget.page.build.isEmpty) return;
    if (build == widget.page.build || _getting) return;
    if (_got != build) {
      _getting = true;
      await widget.renew();
      _getting = false;
      _got = build;
    }
    if (mounted && !_busy) widget.reload();
  }

  @override
  Widget build(BuildContext context) => Stack(
    children: [
      Positioned.fill(child: widget.child),
      Positioned(
        top: AppSpacing.sm,
        left: 0,
        right: 0,
        child: ValueListenableBuilder<bool>(
          valueListenable: widget.relay.online,
          builder: (context, online, _) => online
              ? const SizedBox.shrink()
              : Center(
                  child: Icon(
                    Icons.cloud_off,
                    key: const Key('server-offline'),
                    color: context.tone(Tone.danger),
                    semanticLabel: 'server not answering',
                  ),
                ),
        ),
      ),
    ],
  );
}
