/// Keeps a step away from an X server that hangs. Python:
/// `nolimit/deskless.py` says why.
library;

import 'dart:async';
import 'dart:io';
import 'dart:typed_data';

import 'package:board/src/places.dart';

const String _sockets = '/tmp/.X11-unix';
const String _xvfb = '/usr/bin/Xvfb';
const Duration _limit = Duration(seconds: 3);
const int _full = 11; // EAGAIN: nobody takes the connections
final RegExp _local = RegExp(r'^(?:unix)?:(\d+)(?:\.\d+)?$');

// The first words of the X11 protocol, without a login.
final Uint8List _hello = Uint8List.fromList([
  ...[0x6c, 0, 11, 0],
  ...List.filled(8, 0),
]);

/// Looks at the desktop that a step would use.
class Desktop {
  /// With the display of [env]; the servers listen in [sockets].
  const new(this.env, {this.sockets = _sockets, this.limit = _limit});

  /// The environment.
  final Map<String, String> env;

  /// The folder of the sockets.
  final String sockets;

  /// How long a server may think.
  final Duration limit;

  /// Whether the X server of [display] is there and never answers. A "no" is
  /// an answer.
  Future<bool> hangs(String display) async {
    final number = _local.firstMatch(display)?.group(1);
    if (number == null) return false;
    final address = InternetAddress('$sockets/X$number', type: .unix);
    Socket? server;
    try {
      server = (await Socket.connect(address, 0, timeout: limit))
        ..done.ignore()
        ..add(_hello);
      // A server that closes the connection answered too.
      await server.isEmpty.timeout(limit);
      return false;
    } on TimeoutException {
      return true;
    } on SocketException catch (error) {
      // No server: a program sees that at once.
      final code = error.osError?.errorCode;
      return code == _full || (code == null && server == null);
    } finally {
      server?.destroy();
    }
  }

  /// The folder of an Xvfb that leaves the graphics card alone.
  Future<String> _noGlx() async {
    final folder = '${runRoot(env)}/xvfb-no-glx';
    final shim = '$folder/Xvfb';
    if (!isThere(shim)) {
      Directory(folder).createSync(recursive: true);
      final part = File('$folder/Xvfb.$pid')
        ..writeAsStringSync('#!/bin/sh\nexec $_xvfb "\$@" -extension GLX\n');
      await Process.run('/usr/bin/chmod', ['755', part.path]);
      if (!isThere(shim)) part.renameSync(shim);
    }
    return folder;
  }

  /// Empty displays, and [path] after the Xvfb without GLX, when the desktop
  /// hangs; else nothing.
  Future<Map<String, String>> names(String path) async =>
      await hangs(env['DISPLAY'] ?? '')
      ? {
          'DISPLAY': '',
          'WAYLAND_DISPLAY': '',
          'PATH': '${await _noGlx()}:$path',
        }
      : const {};
}
