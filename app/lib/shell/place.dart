/// Where he is in the app, kept so that an update can close it under him and
/// bring him back (kuhy, 2027-01-01: "make it so it updates even if app is in
/// use and it does not break the use"). `Still.kt` tells the app store when
/// that is; DOCS-native-app-update.md.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:flutter/gestures.dart' show kTouchSlop;
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/model/json.dart';

/// A view shorter than this is no page that he reads down or turns: a row of
/// chips.
const _kPageHeight = 200.0;

/// How long a page may take to grow as long as it was.
const _kGrowPatience = Duration(seconds: 15);

/// The tab each sheet that can be brought back lies over, by what its address
/// names (`/#task=<id>`, page_address.dart).
const _sheets = {'task': 'board', 'session': 'sessions', 'note': 'archive'};

/// The place of this app (tests put a fresh one in).
Place place = Place();

/// What is open, how far it is scrolled, and whether a restart would lose
/// anything of it. It does nothing before [open], so nothing on the PC page.
class Place extends NavigatorObserver {
  /// A place that talks to Android over [channel].
  new({this.channel = const MethodChannel('todoimpl/place')});

  static const _kept = 'todoimpl.place';

  /// `Still.kt`.
  final MethodChannel channel;

  SharedPreferences? _prefs;
  String _tab = 'board';
  bool _keyboard = false;
  bool _told = false;

  /// The pages and sheets over the shell.
  final List<Route<dynamic>> _over = [];

  /// The ones he tapped in: what a tap opened or picked there is not kept.
  final Set<Route<dynamic>> _tapped = {};

  /// The tabs with a search, a filter or a pick that is not kept.
  final Set<String> _holds = {};
  final Map<String, double> _scroll = {};

  /// The sheet and the scrolls to bring back.
  (String, String)? _sheet;
  Map<String, double> _wanted = const {};
  Timer? _patience;

  /// Starts to keep the place in [prefs]; after an update the last one waits
  /// to be taken ([back]).
  Future<void> open(SharedPreferences prefs) async {
    _prefs = prefs;
    final Json kept;
    try {
      if (await channel.invokeMethod<bool>('back') != true) return;
      kept = jsonDecode(prefs.getString(_kept) ?? '{}') as Json;
    } on Object catch (e) {
      debugPrint('TodoImpl: no place to go back to: $e');
      return;
    } finally {
      _tell();
    }
    _sheet = _named(str(kept, 'at'));
    _wanted = {
      for (final MapEntry(:key, :value)
          in objOr(kept, 'scroll')?.entries ??
              const <MapEntry<String, dynamic>>[])
        if (value is num) key: value.toDouble(),
    };
    _patience = Timer(_kGrowPatience, _settled);
  }

  /// The id of the [what] (`task`, `session`, `note`) whose sheet was open;
  /// told once.
  String? back(String what) {
    if (_sheet case (final kind, final id) when kind == what) {
      _sheet = null;
      return id;
    }
    return null;
  }

  static (String, String)? _named(String address) {
    final hash = address.split('#');
    final at = hash.length == 2 ? hash[1].indexOf('=') : -1;
    if (at < 1) return null;
    final what = hash[1].substring(0, at);
    final id = hash[1].substring(at + 1);
    return _sheets.containsKey(what) && id.isNotEmpty ? (what, id) : null;
  }

  /// The tab he is on.
  set tab(String key) {
    _tab = key;
    _tell();
  }

  /// Whether the tab [key] shows something that a restart would lose.
  void holds(String key, bool something) {
    if (something ? _holds.add(key) : _holds.remove(key)) _tell();
  }

  /// Whether the keyboard is open: he writes.
  set keyboard(bool open) {
    if (open == _keyboard) return;
    _keyboard = open;
    _tell();
  }

  /// He tapped: on a sheet and on the Usage tab, which say nothing of what
  /// they hold, that counts as something to lose.
  void tapped() {
    final top = _over.lastOrNull;
    if (top != null) {
      _tapped.add(top);
    } else if (_tab == 'usage') {
      _holds.add(_tab);
    }
    _tell();
  }

  /// His finger is on the screen: nothing moves by itself any more.
  void touched() {
    if (_wanted.isNotEmpty) _settled();
  }

  void _settled() {
    _patience?.cancel();
    _wanted = const {};
  }

  /// Whether the page would come back as it is.
  @visibleForTesting
  bool get keeps {
    if (_keyboard || _holds.contains(_tab) || _over.length > 1) return false;
    final top = _over.firstOrNull;
    if (top == null) return true;
    final sheet = _named(top.settings.name ?? '');
    return sheet != null && _sheets[sheet.$1] == _tab && !_tapped.contains(top);
  }

  void _tell() {
    if (_prefs == null || keeps == _told) return;
    _told = keeps;
    unawaited(
      channel
          .invokeMethod<void>('keeps', _told)
          .onError((e, _) => debugPrint('TodoImpl: place: $e')),
    );
  }

  void _keep() {
    unawaited(
      _prefs?.setString(
        _kept,
        jsonEncode({
          'at': _over.firstOrNull?.settings.name ?? '',
          'scroll': _scroll,
        }),
      ),
    );
  }

  /// The view at [id] is now [at] its place; a view that was further down
  /// before the update goes there as soon as it is long enough.
  void scrolled(String id, ScrollPosition at) {
    final wanted = _wanted[id];
    if (wanted != null) {
      final to = min(wanted, at.maxScrollExtent);
      if (to == wanted) _wanted = {..._wanted}..remove(id);
      if ((to - at.pixels).abs() > 1) at.jumpTo(to);
      return;
    }
    if (_prefs == null || ((_scroll[id] ?? 0) - at.pixels).abs() <= 1) return;
    _scroll[id] = at.pixels;
    _keep();
  }

  @override
  void didPush(Route<dynamic> route, Route<dynamic>? previousRoute) {
    if (previousRoute == null) return;
    _over.add(route);
    _keep();
    _tell();
  }

  @override
  void didPop(Route<dynamic> route, Route<dynamic>? previousRoute) =>
      _gone(route);

  @override
  void didRemove(Route<dynamic> route, Route<dynamic>? previousRoute) =>
      _gone(route);

  void _gone(Route<dynamic> route) {
    if (!_over.remove(route)) return;
    _tapped.remove(route);
    final name = route.settings.name;
    _scroll.removeWhere((id, _) => id.startsWith('$name|'));
    _keep();
    _tell();
  }
}

/// Tells [place] of each tap, each scroll and the keyboard in [child], the
/// whole app.
class KeepPlace extends StatefulWidget {
  /// Creates the listener.
  const new({required this.child, super.key});

  /// The app.
  final Widget child;

  @override
  State<KeepPlace> createState() => _KeepPlaceState();
}

class _KeepPlaceState extends State<KeepPlace> {
  Offset? _down;

  /// The same view gets the same name in the next build: its page's address
  /// and the keys above it.
  static String _id(BuildContext view, Axis axis) {
    final keys = <String>[axis.name];
    view.visitAncestorElements((e) {
      if (e.widget.key case ValueKey<String>(:final value)) keys.add(value);
      return e.widget is! Navigator;
    });
    return '${ModalRoute.settingsOf(view)?.name}|${keys.join('|')}';
  }

  bool _seen(BuildContext? view, ScrollMetrics at) {
    if (view == null || !view.mounted) return false;
    // The board and Usage turn their pages sideways.
    final height = at.axis == Axis.vertical
        ? at.viewportDimension
        : view.size?.height ?? 0;
    if (height < _kPageHeight) return false;
    final position = Scrollable.maybeOf(view)?.position;
    if (position != null) place.scrolled(_id(view, at.axis), position);
    return false;
  }

  @override
  Widget build(BuildContext context) {
    place.keyboard = MediaQuery.viewInsetsOf(context).bottom > 0;
    return Listener(
      onPointerDown: (e) {
        _down = e.position;
        place.touched();
      },
      onPointerUp: (e) {
        final down = _down;
        if (down != null && (e.position - down).distance < kTouchSlop) {
          place.tapped();
        }
      },
      child: NotificationListener<ScrollMetricsNotification>(
        onNotification: (n) => _seen(n.context, n.metrics),
        child: NotificationListener<ScrollEndNotification>(
          onNotification: (n) => _seen(n.context, n.metrics),
          child: widget.child,
        ),
      ),
    );
  }
}
