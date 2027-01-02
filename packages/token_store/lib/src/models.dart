/// The newest model of a family, from the list that the board fetched.
///
/// The Python twin is `server/todoimpl/modelfeed.py`.
library;

import 'package:token_store/src/files.dart';
import 'package:token_store/src/record.dart';

/// The newest ones when this was written; the list only goes above them.
const List<String> kBuiltinModels = [
  'claude-fable-5-2', 'claude-opus-5-6', 'claude-sonnet-5-6', //
  'claude-haiku-5-5',
];

final RegExp _id = RegExp(
  r'^claude-([a-z]+)-([0-9]+)(?:-([0-9]{1,2}))?(?:-[0-9]{8})?$',
);

/// The newest id of [family] in the list at [path] and in [kBuiltinModels].
String newestModel(String family, String path) {
  final listed = readObject(path)?['models'];
  final ids = [
    ...kBuiltinModels,
    if (listed is List<Object?>)
      for (final row in listed.whereType<Json>())
        if (row['id'] case final String id) id,
  ];
  var best = (-1, -1);
  var found = '';
  for (final id in ids) {
    final match = _id.firstMatch(id);
    if (match == null || match[1] != family) continue;
    final (major, minor) = (int.parse(match[2]!), int.parse(match[3] ?? '0'));
    if (major > best.$1 || (major == best.$1 && minor > best.$2)) {
      best = (major, minor);
      found = id;
    }
  }
  return found;
}
