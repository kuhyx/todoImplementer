import 'dart:io';

/// A new directory for a test's files, in memory where the PC has a place for
/// it. The app flushes each file it writes, and on a disk that other builds
/// keep busy one flush took seconds: these tests ran into their 30 s limit.
Directory scratchDir(String prefix) {
  final memory = Directory('/dev/shm');
  final base = memory.existsSync() ? memory : Directory.systemTemp;
  return base.createTempSync(prefix);
}
