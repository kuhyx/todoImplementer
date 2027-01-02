/// Old requests leave the database: at the start of the worker, then every 10
/// minutes.
///
/// Nothing else deletes one. In a month they grew past what the database sends
/// in one read: it ended the stream of the worker and the phone got no answer
/// (2026-12-17). A request that was answered goes after an hour, any other
/// one after a day. The id is a ULID, so its age is in its name.
library;

import 'dart:math';

import 'package:rtdb_relay_dart/rtdb_relay_pc.dart';

const _keep = Duration(days: 1);
const _keepAnswered = Duration(hours: 1);
const _batch = 500; // Requests in one PATCH.
const _atOnce = 16; // Reads at the same time.
const _digits = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';

/// When the ULID [rid] was made, in ms since 1970.
int ulidTime(String rid) => rid
    .substring(0, 10)
    .split('')
    .fold(0, (sum, digit) => sum * 32 + _digits.indexOf(digit));

/// Deletes the old requests and returns how many. [isAnswered] saves a read;
/// what it does not know is asked of the database.
Future<int> sweep(
  RtdbClient db,
  DateTime now, {
  bool Function(String rid)? isAnswered,
}) async {
  final root = '${db.layout.root}/requests';
  final cut = now.subtract(_keep).millisecondsSinceEpoch;
  final spent = now.subtract(_keepAnswered).millisecondsSinceEpoch;
  final old = <String>[];
  final unsure = <String>[];
  for (final rid in (await db.keys(root)).where(isValidRid)) {
    final made = ulidTime(rid);
    if (made >= spent) continue;
    final isOld = made < cut || (isAnswered?.call(rid) ?? false);
    (isOld ? old : unsure).add(rid);
  }
  for (var at = 0; at < unsure.length; at += _atOnce) {
    final some = unsure.sublist(at, min(at + _atOnce, unsure.length));
    final members = await Future.wait([
      for (final rid in some) db.keys('$root/$rid'),
    ]);
    for (final (index, names) in members.indexed) {
      if (names.contains('result')) old.add(some[index]);
    }
  }
  for (var at = 0; at < old.length; at += _batch) {
    await db.patch(root, {
      for (final rid in old.skip(at).take(_batch)) rid: null,
    });
  }
  return old.length;
}
