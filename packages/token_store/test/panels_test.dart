import 'dart:io';

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:test/test.dart';
import 'package:token_store/src/api/ab.dart';
import 'package:token_store/src/api/anomalies.dart';
import 'package:token_store/src/api/carry.dart';
import 'package:token_store/src/api/context.dart';
import 'package:token_store/src/api/efficiency.dart';
import 'package:token_store/src/api/export.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/levers.dart';
import 'package:token_store/src/api/model_group.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/api/session_stats.dart';
import 'package:token_store/src/api/sessions.dart';
import 'package:token_store/src/api/token_classes.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/prices.dart';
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
  final limits = readObject(
    '../../server/todoimpl/tokens_api/context_limits.json',
  )!;
  const priceFile = '../../server/todoimpl/tokens/prices.json';
  final book = PriceBook.load(priceFile);
  final source = readObject(priceFile)!['_source']! as String;
  final panels = <String, Json Function(Database db, Filters filters)>{
    'ab': ab,
    'anomalies': anomalies,
    'carry': carry,
    'context': (db, filters) => contextFiles(db, filters, limits),
    'context_file': (db, filters) => contextFile(db, filters.query)!,
    'efficiency': (db, filters) => efficiency(db, filters, '$root$home'),
    'export': export,
    'levers': (db, filters) => levers(db, filters, home),
    'session': (db, filters) => sessionDetail(db, filters.query)!,
    'session_stats': sessionStats,
    'sessions': sessions,
    'token_classes': (db, filters) => tokenClasses(db, filters, book, source),
    'overview': (db, filters) => overview(db, filters, home),
  };
  final all = pythonJsonDecode(File(path).readAsStringSync())! as Json;
  final db = sqlite3.open(all['store']! as String, mode: OpenMode.readOnly);
  addGroupFunctions(db);
  tearDownAll(db.close);
  for (final one in (all['found']! as List<Object?>).cast<Json>()) {
    final (panel, query) = (one['panel']! as String, one['query']! as String);
    test('$panel $query', () {
      final filters = Filters.read(db, query, all['now']! as double);
      expect(panels[panel]!(db, filters), one['out']);
    });
  }
}
