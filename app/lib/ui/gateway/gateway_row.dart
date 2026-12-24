/// One provider connection of the reconnect panel.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/ui/board/glyphs.dart';
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/shade.dart';

/// How the last press on a row went.
typedef GatewayOutcome = ({bool ok, String text});

/// The connection's state in words: the gateway's own status and last error.
String gatewayState(Json conn) {
  final status = str(conn, 'status');
  final error = str(conn, 'error');
  return [
    str(conn, 'state'),
    if (status.isNotEmpty) ' ($status)',
    if (error.isNotEmpty) ': $error',
  ].join();
}

(IconData, Color) _glyph(String state) => switch (state) {
  'ok' => (Icons.check_circle_outline, AppPalette.success),
  'cooling' => (Icons.ac_unit, AppPalette.accent),
  'off' => (Icons.power_off_outlined, AppPalette.mutedOnDark),
  _ => (Icons.error_outline, AppPalette.danger),
};

/// The row of [conn].
class GatewayRow extends StatefulWidget {
  /// Creates the row.
  const new({
    required this.conn,
    required this.load,
    required this.waiting,
    required this.outcome,
    required this.onOpen,
    required this.onDashboard,
    required this.onKey,
    required this.onPaste,
    required this.onSignIn,
    required this.onTest,
    super.key,
  });

  /// The `connections` entry.
  final Json conn;

  /// The press that runs, null when none does.
  final LoadSteps? load;

  /// A press is running.
  bool get busy => load != null;

  /// The sign-in that waits for his approval, if one does.
  final Json? waiting;

  /// How the last press went.
  final GatewayOutcome? outcome;

  /// Opens a provider's page.
  final void Function(String url) onOpen;

  /// Opens the gateway's dashboard (OAuth logins).
  final VoidCallback onDashboard;

  /// Saves a typed key.
  final void Function(String key) onKey;

  /// Saves the copied key.
  final VoidCallback onPaste;

  /// Starts the board's sign-in.
  final VoidCallback onSignIn;

  /// Tests the connection again.
  final VoidCallback onTest;

  @override
  State<GatewayRow> createState() => _GatewayRowState();
}

class _GatewayRowState extends State<GatewayRow> {
  final _key = TextEditingController();

  @override
  void dispose() {
    _key.dispose();
    super.dispose();
  }

  void _save() {
    final key = _key.text.trim();
    _key.clear();
    if (key.isNotEmpty) widget.onKey(key);
  }

  Widget _button(String id, IconData icon, String tip, VoidCallback onTap) =>
      IconButton(
        key: Key('gw-$id-${str(widget.conn, 'id')}'),
        tooltip: tip,
        icon: Icon(icon),
        onPressed: widget.busy ? null : onTap,
      );

  /// The ways to a new key: its page, a sign-in, the field, the clipboard.
  List<Widget> _keyTools(String name) => [
    _button(
      'page',
      Icons.key_outlined,
      'Get a $name key',
      () => widget.onOpen(str(widget.conn, 'keyPage')),
    ),
    if (widget.waiting case final w?)
      _button(
        'approve',
        Icons.how_to_reg_outlined,
        ['Approve $name', str(w, 'code')].join(' ').trim(),
        () => widget.onOpen(str(w, 'url')),
      )
    else if (flag(widget.conn, 'signIn'))
      _button('signin', Icons.login, 'Sign $name in', widget.onSignIn),
    SizedBox(
      width: 180,
      child: TextField(
        key: Key('gw-key-${str(widget.conn, 'id')}'),
        controller: _key,
        enabled: !widget.busy,
        obscureText: true,
        onSubmitted: (_) => _save(),
      ),
    ),
    _button('save', Icons.check, 'Save the key for $name', _save),
    _button(
      'paste',
      Icons.content_paste,
      'Save the copied key for $name',
      widget.onPaste,
    ),
  ];

  @override
  Widget build(BuildContext context) {
    final conn = widget.conn;
    final name = str(conn, 'name');
    final said = gatewayState(conn);
    final (icon, color) = _glyph(str(conn, 'state'));
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
      child: Wrap(
        crossAxisAlignment: WrapCrossAlignment.center,
        spacing: AppSpacing.sm,
        children: [
          tapTip(
            said,
            Icon(icon, color: context.shade(color), semanticLabel: said),
          ),
          SizedBox(
            width: 160,
            child: Text(name, overflow: TextOverflow.ellipsis),
          ),
          if (str(conn, 'auth') == 'apikey')
            ..._keyTools(name)
          else
            _button(
              'dashboard',
              Icons.open_in_new,
              'Reconnect $name in the dashboard',
              widget.onDashboard,
            ),
          _button('test', Icons.refresh, 'Test $name again', widget.onTest),
          if (widget.load case final load?)
            LoadProgress(load)
          else if (widget.waiting != null)
            const Icon(
              Icons.hourglass_top,
              semanticLabel: 'Waiting for the approval',
            ),
          if (widget.outcome case final out?)
            tapTip(
              out.text,
              Icon(
                out.ok ? Icons.check : Icons.close,
                key: Key('gw-said-${str(conn, 'id')}'),
                color: out.ok ? AppPalette.success : AppPalette.danger,
                semanticLabel: out.text,
              ),
            ),
        ],
      ),
    );
  }
}
