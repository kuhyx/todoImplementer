/// What the board measured of each held build outlives a restart of the board.
/// Python: `runner/heldsave.py`; both read the file of the other.
library;

import 'package:board/src/files.dart';
import 'package:board/src/queue/ticket.dart';
import 'package:board/src/watch/meter.dart';
import 'package:python_compat/python_compat.dart';

const String _file = 'held-meters.json';

/// A held build, how it does, and whose it is.
class Held {
  /// The build of [ticket].
  new(
    this.ticket,
    this.meter, {
    this.repo,
    this.asked = false,
    this.filed = false,
  });

  /// Its ticket.
  Ticket ticket;

  /// What it used and waited for.
  final Meter meter;

  /// Its repo, once somebody [asked] and there is one.
  String? repo;

  /// Whether its card and repo were looked up.
  bool asked;

  /// Whether it has its ticket in the report.
  bool filed;
}

/// Writes down each of [builds] in [base].
void saveHeld(String base, Iterable<Held> builds) {
  final data = [
    for (final Held(:ticket, :meter, :repo, :asked, :filed) in builds)
      {
        'ticket': {
          'seq': ticket.number,
          'pid': ticket.pid,
          'state': ticket.state,
          'card': ticket.card,
          'command': ticket.command,
          'since': ticket.since,
          'board': ticket.isBoard,
        },
        'meter': meter.toJson(),
        'more': {'repo': repo, 'asked': asked, 'filed': filed},
      },
  ];
  // Each 2 s, and a lost one costs little.
  writeText('$base/$_file', pythonJsonEncode(data), durable: false);
}

Held? _readOne(Object? one) {
  if (one case {
    'ticket': {
      'seq': final int number,
      'pid': final int pid,
      'state': final String state,
      'card': final String card,
      'command': final String command,
      'since': final String since,
      'board': final bool isBoard,
    },
    'meter': final Map<String, Object?> meter,
    'more': {
      'repo': final String? repo,
      'asked': final bool asked,
      'filed': final bool filed,
    },
  }) {
    final ticket = Ticket(
      number,
      pid: pid,
      state: state,
      card: card,
      command: command,
      since: since,
      isBoard: isBoard,
    );
    final Meter known;
    try {
      known = Meter.fromJson(meter);
      // ignore: avoid_catching_errors, a cast tells an older form.
    } on TypeError {
      return null;
    }
    return Held(ticket, known, repo: repo, asked: asked, filed: filed);
  }
  return null;
}

/// The builds of the last [saveHeld]. One that does not read is left out.
List<Held> loadHeld(String base) => switch (readJson('$base/$_file')) {
  final List<Object?> all => all.map(_readOne).nonNulls.toList(),
  _ => const [],
};
