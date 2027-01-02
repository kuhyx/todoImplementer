import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:board/board.dart';
import 'package:phone_relay/src/board_server.dart';
import 'package:phone_relay/src/connection.dart';
import 'package:phone_relay/src/signals.dart';
import 'package:phone_relay/src/worker.dart';

const _look = Duration(seconds: 10);

/// Where this program is on the disk. A newer build of it moves the old one.
String _ownPath() => Link('/proc/self/exe').targetSync();

/// `relay_worker` serves the phone until its stdin ends: the server that
/// started it holds the other end. It also ends when a newer build of it took
/// its place. The first line of stdin says which server:
/// `{"port": ..., "token": ..., "build": ..., "version": ...}`.
///
/// For each change of a banner of the board it prints a line
/// `{"status": "relay", "cause": ...}`.
Future<void> main(List<String> words) async {
  final lines = StreamIterator(
    stdin.transform(utf8.decoder).transform(const LineSplitter()),
  );
  final first = await lines.moveNext() ? lines.current : '';
  final Object? said;
  try {
    said = jsonDecode(first);
  } on FormatException {
    return _usage();
  }
  if (said
      case {
        'port': final int port,
        'token': final String token,
        'build': final String build,
        'version': final String version,
      }
      when words.isEmpty) {
    final own = _ownPath();
    final env = Platform.environment;
    final worker = RelayWorker(
      BoardServer(port: port, token: token),
      connection: Connection(env),
      root: runRoot(env),
      release: (version: version, build: build),
      signals: Signals(
        (banner, cause) =>
            stdout.writeln(jsonEncode({'status': banner.name, 'cause': cause})),
      ),
    );
    unawaited(worker.run());
    var isOver = false;
    final over = lines.moveNext().whenComplete(() => isOver = true);
    while (!isOver && _ownPath() == own) {
      await Future.any([over, Future<void>.delayed(_look)]);
    }
    // With its server gone nothing that runs can end well.
    if (!isOver) await worker.stop();
    await stdout.flush();
    exit(0);
  }
  return _usage();
}

void _usage() {
  stderr.writeln('usage: relay_worker < PIPE (its first line is the server)');
  exitCode = 2;
}
