import 'dart:io';

import 'package:token_store/src/program.dart';

Future<void> main(List<String> arguments) async {
  // A reader of an isolate that is out of time must not keep the program.
  exit(await runIngest(arguments));
}
