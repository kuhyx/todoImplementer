/// Where the relay connects and as whom: all of it is in `~/.config`.
library;

import 'dart:io';

import 'package:crdt_sync/crdt_sync.dart';
import 'package:crdt_sync/crdt_sync_io.dart';
import 'package:rtdb_relay_dart/rtdb_relay_pc.dart';

/// The tree of the app: what stays clear, and what is sealed as one unit.
final relayLayout = RelayLayout(
  'todoimpl/v1',
  clear: const ['meta', 'rev', ...kRelayClear],
  units: const {
    'pack/*': {},
    'delta/*/*': {},
    'presence/clients/*': {'seen'},
    ...kRelayUnits,
  },
);

const _app = 'todoImplementer';
final _sandbox = RegExp(r'^sandbox/[a-z0-9_-]+$');

/// What one worker needs to connect.
class Connection {
  /// As the user of the home in [environment]: only that home counts.
  const new(this.environment);

  /// The environment of the program.
  final Map<String, String> environment;

  File _config(String name) {
    final home = environment['HOME'] ?? '';
    if (home.isEmpty) throw const SetupError('HOME is not set');
    return File('$home/.config/$name');
  }

  /// Empty for the live tree, or the sandbox of a test build of the app. A
  /// typo must never serve the live tree.
  String get namespace {
    const name = 'TODOIMPL_RELAY_NAMESPACE';
    final said = environment[name] ?? '';
    if (said.isNotEmpty && !_sandbox.hasMatch(said)) {
      throw SetupError("$name must be empty or sandbox/<name>, got '$said'");
    }
    return said;
  }

  /// The database, signed in as this app.
  Future<Endpoint> endpoint() async {
    final FirebaseConfig config;
    try {
      config = await loadFirebaseConfig(
        file: _config('crdt-sync/firebase.json'),
      );
    } on ConfigException catch (error) {
      throw SetupError('no settings for the database (${error.message})');
    }
    final session = FileCredentialStore(_config('$_app/firebase_auth.json'));
    return await connect(_app, config: config, store: session);
  }

  /// The passphrase that the synced apps share.
  Future<String> passphrase() =>
      readPassphrase(file: _config('crdt-sync/password'));

  /// The unlocked tree at [at]: it seals all that is written in it.
  Future<RtdbClient> open(
    Endpoint at, {
    Argon2Params params = Argon2Params.recommended,
  }) async {
    final db = RtdbClient(
      layout: relayLayout,
      databaseUrl: at.url,
      idToken: at.idToken,
      httpClient: at.newHttp(),
      namespace: namespace,
      sealRequired: true,
    );
    try {
      final key = await unlockRelay(db, await passphrase(), params: params);
      db.sealer = RelaySealer(key.cipher(), layout: relayLayout);
      return db;
    } on Object {
      db.close();
      rethrow;
    }
  }
}

/// The name of this worker, made once below the run [root].
Future<String> workerId(String root) async {
  final file = File('$root/relay/device_id');
  file.parent.createSync(recursive: true);
  return (await loadDeviceIdentity(file)).deviceId;
}
