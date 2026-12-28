import 'package:todo_implementer/sync/page_address.dart';

/// A browser history in memory: [back] and [type] are what kuhy does.
class FakeBar implements AddressBar {
  /// Opens the page at [first].
  new([String first = '/']) : entries = [first];

  /// Every entry, oldest first.
  final List<String> entries;
  int _at = 0;
  void Function(String address)? _onMove;

  @override
  String get current => entries[_at];

  @override
  void push(String address) {
    entries
      ..removeRange(_at + 1, entries.length)
      ..add(address);
    _at++;
  }

  @override
  void replace(String address) => entries[_at] = address;

  @override
  void listen(void Function(String address) onMove) => _onMove = onMove;

  @override
  String title = '';

  /// The Back button.
  void back() {
    _at--;
    _onMove?.call(current);
  }

  /// The Forward button.
  void forward() {
    _at++;
    _onMove?.call(current);
  }

  /// A hash typed into the address bar.
  void type(String address) {
    push(address);
    _onMove?.call(current);
  }
}
