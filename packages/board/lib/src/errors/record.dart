/// One error of an app, as `app-error.schema.json` says it.
library;

import 'package:python_compat/python_compat.dart';

final RegExp _name = pythonRegExp(r'^[a-z0-9][a-z0-9_-]*$');
final RegExp _slug = pythonRegExp(r'^[^/\s]+/[^/\s]+$');
final RegExp _word = pythonRegExp(r'^\S+$');

/// One error or slow wait, however often it was seen.
class AppError {
  /// With every field of the contract.
  const new({
    required this.app,
    required this.repo,
    required this.signature,
    required this.kind,
    required this.message,
    required this.count,
    required this.firstSeen,
    required this.lastSeen,
    this.build = 0,
    this.topFrame,
    this.versionName,
    this.detail,
    this.isOpen = true,
  });

  /// The record in [raw]; null when it breaks the contract.
  static AppError? parse(Object? raw) {
    if (raw
        case {
          'app': final String app,
          'repo': final String repo,
          'signature': final String signature,
          'kind': final String kind && != '',
          'message': final String message,
          'count': final int count && >= 1,
          'first_seen': final String firstSeen && != '',
          'last_seen': final String lastSeen && != '',
          'build': final int build && >= 0,
        }
        when _name.hasMatch(app) &&
            _slug.hasMatch(repo) &&
            _word.hasMatch(signature)) {
      final more = [
        for (final name in ['top_frame', 'version_name', 'detail']) raw[name],
      ];
      final isOpen = raw.containsKey('open') ? raw['open'] : true;
      if (isOpen is! bool || more.any((it) => it is! String?)) return null;
      final [top, version, detail] = more.cast<String?>();
      return AppError(
        app: app,
        repo: repo,
        signature: signature,
        kind: kind,
        message: message,
        count: count,
        firstSeen: firstSeen,
        lastSeen: lastSeen,
        build: build,
        topFrame: top,
        versionName: version,
        detail: detail,
        isOpen: isOpen,
      );
    }
    return null;
  }

  /// The name of the app.
  final String app;

  /// `owner/name`.
  final String repo;

  /// The same for the same error.
  final String signature;

  /// Such as `perf.slow`.
  final String kind;

  /// What the app said.
  final String message;

  /// How often it was seen.
  final int count;

  /// When it was seen first.
  final String firstSeen;

  /// When it was seen last.
  final String lastSeen;

  /// The number of the build; 0 when the app gave none.
  final int build;

  /// Where in the code it was.
  final String? topFrame;

  /// The version of the app.
  final String? versionName;

  /// What else is known.
  final String? detail;

  /// Its source does not call it fixed.
  final bool isOpen;

  /// The id of its ticket: `app:signature`.
  String get key => '$app:$signature';
}
