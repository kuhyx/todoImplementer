import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/archive_store_base.dart';

export 'package:todo_implementer/sync/archive_store_base.dart';

/// The store this platform uses.
ArchiveStore platformArchiveStore() => const _None();

/// Keeps nothing: localStorage holds 5 MB in all, and the PC is right here.
class _None implements ArchiveStore {
  const new();

  @override
  Future<Json?> load() async => null;

  @override
  Future<void> save(Json copy) async {}
}
