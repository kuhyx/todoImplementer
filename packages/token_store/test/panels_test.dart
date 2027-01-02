import 'dart:io';

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:test/test.dart';
import 'package:token_store/src/api/context.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/items.dart';
import 'package:token_store/src/api/model_group.dart';
import 'package:token_store/src/api/panels.dart';
import 'package:token_store/src/api/sessions.dart';
import 'package:token_store/src/places.dart';
import 'package:token_store/src/record.dart';

/// Each panel over a copy of the real store, against the answers of the Python
/// twin (tool/write_panel_answers.py) in the file that TOKEN_ANSWERS names.
void main() {
  final path = Platform.environment['TOKEN_ANSWERS'];
  if (path == null) {
    test('the real store', () {}, skip: 'TOKEN_ANSWERS names no answers');
    return;
  }
  final home = Platform.environment['HOME']!;
  // The folder that stands for / in both versions.
  final root = Platform.environment['TODOIMPL_ROOT'] ?? '';
  final panels = <String, PanelBuild>{
    for (final panel in allPanels(
      home: '$root$home',
      root: root,
      data: '../../server/todoimpl',
    ))
      panel.name: panel.build,
    'context_file': (db, filters) => contextFile(db, filters.query)!,
    'items': (db, filters) => items(db, filters, Places.here().board),
    'session': (db, filters) => sessionDetail(db, filters.query)!,
  };
  final all = pythonJsonDecode(File(path).readAsStringSync())! as Json;
  final db = sqlite3.open(all['store']! as String, mode: OpenMode.readOnly);
  addGroupFunctions(db);
  tearDownAll(db.close);
  for (final one in (all['found']! as List<Object?>).cast<Json>()) {
    final (panel, query) = (one['panel']! as String, one['query']! as String);
    test('$panel $query', () {
      final filters = Filters.read(db, query, all['now']! as double);
      expect(_plain(panels[panel]!(db, filters)), _plain(one['out']));
    });
  }
}

/// [value] with the means to 14 digits: Python takes them from fractions, so
/// the last digit of a double can differ.
Object? _plain(Object? value) => switch (value) {
  final List<Object?> list => [for (final item in list) _plain(item)],
  final Json row => {
    for (final MapEntry(:key, value: found) in row.entries)
      key: key == 'mean_usd' && found is num
          ? found.toDouble().toStringAsPrecision(14)
          : _plain(found),
  },
  _ => value,
};
