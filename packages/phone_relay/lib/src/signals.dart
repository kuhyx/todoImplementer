/// What the board shows of this worker, so that it never fails in silence.
library;

/// The three banners of the board (`relay/status.py`).
enum Banner {
  /// The relay does not serve.
  relay,

  /// The database did not take a ping.
  notify,

  /// A node that nobody can read: the phone keeps an old list.
  stuck,
}

/// Says each change of a banner once.
class Signals {
  /// [say] gets the cause of a banner, or null when all is well again.
  new(this._say);

  final void Function(Banner banner, String? cause) _say;
  final Map<Banner, String?> _now = {};

  /// Shows [cause] on [banner].
  void fail(Banner banner, String cause) => _set(banner, cause);

  /// Takes [banner] away.
  void ok(Banner banner) => _set(banner, null);

  void _set(Banner banner, String? cause) {
    if (_now.containsKey(banner) && _now[banner] == cause) return;
    _now[banner] = cause;
    _say(banner, cause);
  }
}
