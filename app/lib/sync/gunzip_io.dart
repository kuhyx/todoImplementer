import 'dart:io';

/// The phone reads the logs.
const kReadsLogs = true;

/// The bytes in [zipped].
List<int> gunzip(List<int> zipped) => gzip.decode(zipped);
