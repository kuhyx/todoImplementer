import 'package:material_ui/material_ui.dart';

/// The browser's address bar and its history.
abstract interface class AddressBar {
  /// Path and hash now (`/issues#task=1fa1b2c3-0`).
  String get current;

  /// Goes to [address]: Back returns to the one before.
  void push(String address);

  /// Shows [address] in place of the current one.
  void replace(String address);

  /// Calls [onMove] with the new address on Back, Forward and a hash typed
  /// by hand.
  void listen(void Function(String address) onMove);

  /// The name of the tab, which is also the window's.
  set title(String name);
}

/// The page's name while nothing waits for him.
const kPageTitle = 'todoImplementer';

/// The address of a card's sheet, a session's, and the pages over the shell.
String cardAddress(String id) => '/#task=$id';

/// A session's sheet on the Sessions page.
String sessionAddress(String id) => '/sessions#session=$id';

/// A note's sheet on the Notes page.
String archiveAddress(String id) => '/archive#note=$id';

/// An umbrella card's tracking view.
String trackAddress(String id) => '/#umbrella=$id';

/// The issues of one task.
String issuesAddress(String id) => '/issues#task=$id';

/// Keeps the browser's address on what the page shows (kuhy, 2026-12-23: "we
/// lost the full path to notes in url"): a route named with an address
/// (`/#task=<id>`) puts it in the bar while it is open, and Back, Forward or
/// a typed hash open and close such routes ([wanted]).
class PageAddress extends NavigatorObserver {
  /// Starts from the address the page was opened at.
  new(this.bar) : _asked = bar.current.contains('#') {
    bar.listen(_moved);
  }

  /// The browser.
  final AddressBar bar;

  /// An address to open: the browser went there and nothing shows it yet.
  /// Every move notifies, also one to the address wanted before.
  final wanted = AddressWish();

  /// The tab's name now.
  String title = kPageTitle;

  /// Puts how many cards and sessions wait for him in the tab's name, so the
  /// window says it from behind another one. Set at once and not with the
  /// next frame: a tab out of view draws none.
  void waits(int count) {
    final name = count == 0 ? kPageTitle : '($count) $kPageTitle';
    if (name != title) bar.title = title = name;
  }

  String _tab = '/';
  final List<Route<dynamic>> _open = [];
  bool _moving = false;

  /// The current entry of the history was pushed from here, so the one
  /// before it is the page's own too.
  bool _own = false;

  /// The current entry shows what a closed sheet left behind; the next page
  /// takes it over, so opening and closing cards does not pile up entries.
  bool _spare = false;

  /// The browser stands on an address whose page is still to open. That page
  /// may name itself a little differently (`/#task=a&x=1`): it corrects the
  /// address in place, or Back would come here for ever.
  bool _asked;

  String get _top => _open.lastOrNull?.settings.name ?? _tab;

  /// The shell turned to the page at [path] (`/usage`).
  void tab(String path) {
    if (path == _tab) return;
    _tab = path;
    if (_open.isEmpty && !_moving) _show(path);
  }

  /// The page the browser opened at is [path], with nothing over it.
  set home(String path) => _tab = path;

  /// Opens [address] as if he had typed it (a click on a notification).
  void go(String address) {
    if (bar.current != address) bar.push(address);
    _moved(address);
  }

  static bool _named(Route<dynamic> route) {
    final name = route.settings.name ?? '';
    return name.length > 1 && name.startsWith('/');
  }

  @override
  void didPush(Route<dynamic> route, Route<dynamic>? previousRoute) {
    if (!_named(route)) return;
    _open.add(route);
    _show(_top);
  }

  void _show(String address) {
    if (bar.current != address) {
      if (_spare || _asked) {
        bar.replace(address);
      } else {
        bar.push(address);
        _own = true;
      }
    }
    _spare = _asked = false;
  }

  @override
  void didPop(Route<dynamic> route, Route<dynamic>? previousRoute) =>
      _gone(route);

  @override
  void didRemove(Route<dynamic> route, Route<dynamic>? previousRoute) =>
      _gone(route);

  void _gone(Route<dynamic> route) {
    if (!_open.remove(route) || _moving) return;
    if (bar.current == _top) return;
    bar.replace(_top);
    _spare = _own;
  }

  void _moved(String address) {
    _own = _spare = _asked = false;
    if (address == _top) return;
    _moving = true;
    navigator?.popUntil(
      (route) => route.isFirst || route.settings.name == address,
    );
    if (address != _top) {
      _asked = address.contains('#');
      wanted.ask(address);
    }
    _moving = false;
  }
}

/// The address the page was last asked to open.
class AddressWish extends ChangeNotifier {
  /// Null before the first.
  String? value;

  /// Asks for [address].
  void ask(String address) {
    value = address;
    notifyListeners();
  }
}
