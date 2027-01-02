/// The night of kuhy, when he sleeps (`DOCS-phone.md`, "Night").
///
/// The phone is then locked out of the board, and pings wait for the morning.
library;

final _shape = RegExp(r'^([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)$');

/// The hours of the night, in minutes of the local day.
class Night {
  const new _(this._start, this._end);

  /// Of `TODOIMPL_NIGHT` (`HH:MM-HH:MM`); what has another form means that
  /// there is no night.
  factory of(Map<String, String> environment) {
    final match = _shape.firstMatch(
      environment['TODOIMPL_NIGHT'] ?? '22:55-05:55',
    );
    if (match == null) return const Night._(0, 0);
    int at(int group) => int.parse(match[group]!);
    return Night._(at(1) * 60 + at(2), at(3) * 60 + at(4));
  }

  final int _start;
  final int _end;

  /// Whether [now] is in it.
  bool has(DateTime now) {
    final minute = now.hour * 60 + now.minute;
    return _start <= _end
        ? _start <= minute && minute < _end
        : minute >= _start || minute < _end;
  }

  /// How long it still lasts at [now]; zero by day.
  Duration left(DateTime now) {
    if (!has(now)) return Duration.zero;
    DateTime endOn(int day) =>
        DateTime(now.year, now.month, day, _end ~/ 60, _end % 60);
    final today = endOn(now.day);
    return (today.isAfter(now) ? today : endOn(now.day + 1)).difference(now);
  }
}
