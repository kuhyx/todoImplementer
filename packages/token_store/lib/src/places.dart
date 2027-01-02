/// Where the store and its sources are.
library;

import 'dart:io';

/// The folders and files of one user.
class Places {
  /// What [home] has by default; [environment] may move the store and the
  /// cache of the board.
  new(
    this.home, {
    Map<String, String> environment = const {},
    String? root,
    String? store,
    String? report,
  }) : root = root ?? '$home/.claude/projects',
       report = report ?? '$home/.claude/token-report',
       store = store ?? _store(home, environment['TODOIMPL_TOKENS_DB'] ?? ''),
       board = _board(home, environment['TODOIMPL_HOME']);

  /// The ones of this user.
  factory here({String? root, String? store, String? report}) => Places(
    Platform.environment['HOME'] ?? '',
    environment: Platform.environment,
    root: root,
    store: store,
    report: report,
  );

  static String _board(String home, String? named) =>
      named == null || named.isEmpty ? '$home/.cache/todoImplementer' : named;

  static String _store(String home, String named) => named.isEmpty
      ? '$home/data/token-dashboard/tokens.sqlite'
      : named.startsWith('~/')
      ? '$home${named.substring(1)}'
      : named;

  /// The home folder.
  final String home;

  /// The transcripts.
  final String root;

  /// The SQLite file.
  final String store;

  /// The snapshots, the ledger and the prune proposals.
  final String report;

  /// The folder of the board: one folder for each run, and its ledgers.
  final String board;

  /// The last list of models that the board fetched.
  String get models => '$board/models.json';

  /// The folder of Claude Code.
  String get claude => '$home/.claude';

  /// The repositories.
  String get sources => '$home/src';
}
