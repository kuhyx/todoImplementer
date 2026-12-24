/// The OmniRoute reconnect panel (T2636) of the PC page: one row per provider
/// connection, with a new API key, a sign-in (T2639, T2640) or a retest.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/http_calls.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/open_url.dart';
import 'package:todo_implementer/ui/board/glyphs.dart';
import 'package:todo_implementer/ui/gateway/gateway_row.dart';
import 'package:todo_implementer/ui/load_progress.dart';

/// How often a sign-in that waits for his approval is asked about.
const kSigninPoll = Duration(seconds: 3);

const _list = '/api/gateway/connections';

/// The panel.
class GatewayPage extends StatefulWidget {
  /// Creates the panel.
  const new({
    required this.ask,
    required this.origin,
    this.open = openUrl,
    super.key,
  });

  /// Sends one request to the server that served the page.
  final Future<RelayOutcome> Function(HttpCall call) ask;

  /// This page's origin: where OpenRouter's login comes back to.
  final String origin;

  /// Opens a provider's page.
  final void Function(String url) open;

  @override
  State<GatewayPage> createState() => _GatewayPageState();
}

class _GatewayPageState extends State<GatewayPage> {
  List<Json>? _rows;
  String _dashboard = '';
  RelayFailed? _failed;
  Timer? _timer;
  final Map<String, LoadSteps> _busy = {};

  /// Sign-ins waiting for his approval, by connection id.
  final Map<String, Json> _signins = {};
  final Map<String, GatewayOutcome> _outcomes = {};

  @override
  void initState() {
    super.initState();
    unawaited(_read());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  LoadSteps _wait = LoadSteps();

  Future<void> _read() async {
    if (_wait.isFinished) _wait = LoadSteps();
    final out = await _wait.run(() => widget.ask(const HttpCall.read(_list)));
    if (!mounted) return;
    setState(() {
      switch (out) {
        case RelayOk(:final data):
          _rows = objs(data, 'connections');
          _dashboard = str(data, 'dashboard');
          _failed = null;
        case final RelayFailed f:
          _failed = f;
      }
    });
  }

  Future<RelayOutcome> _post(String id, String verb, Json body) => widget.ask(
    HttpCall.write('$_list/${Uri.encodeComponent(id)}/$verb', body),
  );

  /// Puts the fresh [row] in its place and says how its test went.
  void _took(Json row) {
    final id = str(row, 'id');
    _rows = [
      for (final r in _rows ?? <Json>[])
        if (str(r, 'id') == id) row else r,
    ];
    final up = const {'ok', 'cooling'}.contains(str(row, 'state'));
    _outcomes[id] = (ok: up, text: gatewayState(row));
  }

  /// Runs one press on [id]: its row is busy until the answer.
  Future<RelayOutcome> _press(String id, String verb, Json body) async {
    final load = LoadSteps();
    setState(() {
      _busy[id] = load;
      _outcomes.remove(id);
    });
    final out = await load.run(() => _post(id, verb, body));
    if (mounted) {
      setState(() {
        _busy.remove(id);
        if (out is RelayFailed) _outcomes[id] = (ok: false, text: out.error);
      });
    }
    return out;
  }

  Future<void> _send(String id, String verb, Json body) async {
    final out = await _press(id, verb, body);
    if (!mounted || out is! RelayOk) return;
    if (objOr(out.data, 'connection') case final row?) {
      setState(() => _took(row));
    }
  }

  /// Saves the key he copied on the provider's page.
  Future<void> _paste(String id) async {
    String? key;
    try {
      key = (await Clipboard.getData(Clipboard.kTextPlain))?.text?.trim();
    } on Object {
      key = null; // the browser refused the clipboard
    }
    if (!mounted) return;
    if (key == null || key.isEmpty || key.contains(RegExp(r'\s'))) {
      setState(
        () => _outcomes[id] = (
          ok: false,
          text: 'No key read from the clipboard: paste it into the field',
        ),
      );
      return;
    }
    await _send(id, 'key', {'key': key});
  }

  Future<void> _signIn(String id) async {
    final out = await _press(id, 'signin', {'back': widget.origin});
    if (!mounted || out is! RelayOk) return;
    final got = objOr(out.data, 'signin') ?? const {};
    setState(() => _settle(id, got));
    // A browser that blocks this tab leaves the row's approve button.
    if (str(got, 'state') == 'waiting') widget.open(str(got, 'url'));
    _schedule();
  }

  void _schedule() {
    _timer?.cancel();
    if (_signins.isNotEmpty) {
      _timer = Timer(kSigninPoll, () => unawaited(_check()));
    }
  }

  /// Asks once about every sign-in in flight.
  Future<void> _check() async {
    for (final MapEntry(key: id, value: waiting) in _signins.entries.toList()) {
      final out = await _post(id, 'check', const {});
      if (!mounted) return;
      setState(() {
        switch (out) {
          case RelayOk(:final data):
            _settle(id, objOr(data, 'signin') ?? const {});
          case RelayFailed(:final error):
            _outcomes[id] = (ok: false, text: error);
            final now = DateTime.now().millisecondsSinceEpoch / 1000;
            final ends = numOf(waiting, 'expires', double.infinity);
            if (ends < now) _signins.remove(id);
        }
      });
    }
    _schedule();
  }

  /// Takes one answer about a sign-in: it waits on, or ends.
  void _settle(String id, Json got) {
    final state = str(got, 'state', 'none');
    if (state == 'waiting') {
      _signins[id] = got;
      return;
    }
    _signins.remove(id);
    final row = objOr(got, 'connection');
    if (state == 'done' && row != null) return _took(row);
    final said = str(got, 'message');
    _outcomes[id] = (ok: false, text: said.isEmpty ? state : said);
  }

  Widget _row(Json conn) {
    final id = str(conn, 'id');
    return GatewayRow(
      key: Key('gw-$id'),
      conn: conn,
      load: _busy[id],
      waiting: _signins[id],
      outcome: _outcomes[id],
      onOpen: widget.open,
      onDashboard: () => widget.open(_dashboard),
      onKey: (key) => _send(id, 'key', {'key': key}),
      onPaste: () => _paste(id),
      onSignIn: () => _signIn(id),
      onTest: () => _send(id, 'test', const {}),
    );
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Icon(
        Icons.hub_outlined,
        semanticLabel: 'OmniRoute connections',
      ),
      actions: [
        if (_failed case final f?)
          failureGlyph(f, key: const Key('gateway-failed')),
        IconButton(
          key: const Key('gateway-reload'),
          tooltip: 'refresh',
          icon: const Icon(Icons.refresh),
          onPressed: _read,
        ),
      ],
    ),
    body: switch (_rows) {
      null when _failed == null => Center(child: LoadProgress(_wait)),
      final rows => ListView(
        padding: const EdgeInsets.all(AppSpacing.md),
        children: [
          if (_failed case final f?) failureWords(f),
          for (final conn in rows ?? const <Json>[]) _row(conn),
        ],
      ),
    },
  );
}
