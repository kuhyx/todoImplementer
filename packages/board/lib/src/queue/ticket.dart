/// One ticket of the build queue. Python: `runner/buildticket.py`.
library;

import 'dart:io';

/// The folder of the tickets, below the folder of the board.
const String kQueue = 'build.queue';
const int _wide = 120;
const String _board = ' board';
final RegExp _line = RegExp(
  r'^(\d+) (wait|held|gone|parked) (\S+) \((.*)\) since (.+?)( board)?$',
);
final RegExp _digits = RegExp(r'^[0-9]+$');

/// [time] as a ticket says it. Two of them compare as texts.
String stamp(DateTime time) => '$time'.substring(0, 19);

/// The part of [command] that a ticket keeps.
String shortOf(String command) =>
    String.fromCharCodes(command.runes.take(_wide));

/// What a ticket says.
class Ticket {
  /// The ticket [number] with its words.
  const new(
    this.number, {
    this.pid = 0,
    this.state = 'wait',
    this.card = '?',
    this.command = '',
    this.since = '',
    this.isBoard = false,
  });

  /// Reads [path]. One that is gone or says nothing is a waiter without name.
  factory read(String path) {
    final number = int.parse(path.split('/').last);
    var text = '';
    try {
      text = File(path).readAsStringSync().trim();
    } on FileSystemException {
      // Gone.
    }
    final found = _line.firstMatch(text);
    if (found == null) return Ticket(number);
    return Ticket(
      number,
      pid: int.parse(found[1]!),
      state: found[2]!,
      card: found[3]!,
      command: found[4]!,
      since: found[5]!,
      isBoard: found[6] != null,
    );
  }

  /// Its place: a low one goes first.
  final int number;

  /// The process that waits or builds.
  final int pid;

  /// `wait`, `held`, `gone` or `parked`.
  final String state;

  /// Whose build it is.
  final String card;

  /// The start of the command.
  final String command;

  /// Since when it waits, or builds.
  final String since;

  /// Whether the board itself runs it, not a session.
  final bool isBoard;

  /// Its line in the file.
  String get line =>
      '$pid $state $card ($command) since $since${isBoard ? _board : ''}\n';

  /// The same ticket in another [state].
  Ticket as(String state, {String? since}) => Ticket(
    number,
    pid: pid,
    state: state,
    card: card,
    command: command,
    since: since ?? this.since,
    isBoard: isBoard,
  );
}

/// The files of the tickets below [base], the first one first.
List<String> tickets(String base) {
  final folder = Directory('$base/$kQueue');
  if (!folder.existsSync()) return [];
  return [
    for (final entry in folder.listSync(followLinks: false))
      if (_digits.hasMatch(entry.path.split('/').last)) entry.path,
  ]..sort();
}
