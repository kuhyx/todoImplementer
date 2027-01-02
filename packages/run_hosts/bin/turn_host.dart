import 'dart:io';

import 'package:run_hosts/run_hosts.dart';

/// `turn_host RUN STEM` holds one turn of a session.
Future<void> main(List<String> arguments) async {
  if (arguments case [final run, final stem]) {
    await hostTurn(run, stem);
    exit(0);
  }
  stderr.writeln('turn_host RUN STEM');
  exitCode = 2;
}
