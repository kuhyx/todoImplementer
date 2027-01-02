import 'dart:io';

import 'package:run_hosts/run_hosts.dart';

/// `run_host jobhost RUN ID` holds one job of a card.
Future<void> main(List<String> arguments) async {
  if (arguments case ['jobhost', final run, final id]) {
    await hostJob(run, id);
    exit(0);
  }
  stderr.writeln('run_host jobhost RUN ID');
  exitCode = 2;
}
