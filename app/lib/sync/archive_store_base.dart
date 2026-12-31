import 'package:todo_implementer/model/json.dart';

/// The kept copy of the notes; one that fails reads as none.
abstract interface class ArchiveStore {
  /// The kept copy, or null.
  Future<Json?> load();

  /// Keeps [copy] in place of the one before.
  Future<void> save(Json copy);
}
