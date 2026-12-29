/// The repo the last new task went to: a share from another app opens the
/// form with it picked. A store that fails only means none is picked.
library;

import 'package:shared_preferences/shared_preferences.dart';

const _key = 'newtask.last_repo';

/// That repo, or null when no task has gone to one yet.
Future<String?> lastRepo() async {
  try {
    return (await SharedPreferences.getInstance()).getString(_key);
  } on Object {
    return null;
  }
}

/// Keeps [repo] for the next share.
Future<void> keepLastRepo(String repo) async {
  try {
    await (await SharedPreferences.getInstance()).setString(_key, repo);
  } on Object {
    // The next share then opens with no repo picked.
  }
}
