/// The folders of the board, as its environment names them.
library;

import 'dart:io';

String _given(Map<String, String> env, String name, String usual) =>
    switch (env[name]) {
      null || '' => '${env['HOME'] ?? '/root'}/$usual',
      final given => given,
    };

/// The folder of the runs, the build queue and the night worktrees.
String runRoot(Map<String, String> env) =>
    _given(env, 'TODOIMPL_HOME', '.cache/todoImplementer');

/// The folder of the build queue: the one of the runs, unless a test names
/// another.
String buildRoot(Map<String, String> env) =>
    switch (env['TODOIMPL_BUILD_ROOT']) {
      null || '' => runRoot(env),
      final given => given,
    };

/// Where kuhy's clones are.
String sourceRoot(Map<String, String> env) =>
    _given(env, 'TODOIMPL_SRC', 'src');

/// Where apps keep their error state.
String stateRoot(Map<String, String> env) =>
    _given(env, 'TODOIMPL_ERROR_STATE_ROOT', '.local/state');

/// [env] with its temp folder on the disk: /tmp is RAM.
///
/// `TODOIMPL_TMPDIR` names another folder; an empty one changes nothing.
Map<String, String> withDiskTemp(Map<String, String> env) {
  final folder = diskTemp(env);
  return folder == null ? env : {...env, 'TMPDIR': folder};
}

/// The folder on the disk for temp files; null when nothing can write there.
String? diskTemp(Map<String, String> env) {
  final folder = env['TODOIMPL_TMPDIR'] ?? '/var/disktmp';
  if (folder.isEmpty) return null;
  try {
    Directory(folder).createTempSync('.can-write-').deleteSync();
  } on FileSystemException {
    return null;
  }
  return folder;
}

/// Runs [work] with a new folder that goes away after it.
Future<T> withTemp<T>(
  Map<String, String> env,
  Future<T> Function(String folder) work, {
  String? inside,
}) async {
  final top = inside ?? env['TMPDIR'] ?? '/tmp';
  final folder = Directory(top).createTempSync('todoimpl-');
  try {
    return await work(folder.path);
  } finally {
    if (folder.existsSync()) folder.deleteSync(recursive: true);
  }
}

/// The name of [path] in its folder.
String nameOf(String path) => path.substring(path.lastIndexOf('/') + 1);

/// The folder that [path] is in.
String folderOf(String path) {
  final end = path.lastIndexOf('/');
  return end <= 0 ? '/' : path.substring(0, end);
}

/// Whether [path] is [top] or in it.
bool isIn(String path, String top) => path == top || path.startsWith('$top/');

/// Whether [path] is a folder and no link to one.
bool isRealFolder(String path) =>
    FileSystemEntity.typeSync(path, followLinks: false) == .directory;

/// Whether [path] is a link.
bool isLink(String path) => FileSystemEntity.isLinkSync(path);

/// Whether [path] is a file, or a link to one.
bool isFile(String path) => FileSystemEntity.isFileSync(path);

/// Whether [path] is there; a link to nothing is not.
bool isThere(String path) => FileSystemEntity.typeSync(path) != .notFound;
