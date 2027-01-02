import 'dart:io';

import 'package:session_tools/src/places.dart';
import 'package:session_tools/src/search.dart';
import 'package:session_tools/src/system.dart';

/// `wide_search FOLDER find|grep WORD...` becomes that program. A search
/// through a wide folder first skips what nobody looks for, and only a few run
/// at once: their places are in FOLDER.
Future<void> main(List<String> arguments) async {
  if (arguments case [
    final folder,
    final tool && ('find' || 'grep'),
    ...final asked,
  ]) {
    var words = asked;
    final search = Search(
      tool,
      words,
      home: Platform.environment['HOME'] ?? '/',
      current: Directory.current.path,
    );
    final isNested = Platform.environment.containsKey('TODOIMPL_SEARCH');
    final isWide = !isNested && search.isWide;
    if (isWide) {
      joinGroup();
      takePlace(folder);
      final names = search.skipped;
      if (names.isNotEmpty) {
        say(
          'this $tool skips ${names.join(', ')}. To search one, start at it '
          'or name it in the command.',
        );
        words = search.without(names);
      }
      await stderr.flush();
    }
    become(
      '/usr/bin/$tool',
      words,
      environment: {if (isWide) 'TODOIMPL_SEARCH': '1'},
    );
    stderr.writeln('wide_search: /usr/bin/$tool does not start');
    exit(126);
  }
  stderr.writeln('wide_search FOLDER find|grep WORD...');
  exitCode = 2;
}
