/// Which notes a session worked on; the first rule that finds one decides.
/// Python: `tokens/audit/notes_link.py`.
///
/// a: it claimed the note; b: a prompt names a picture of it; c: the first
/// prompt is much like one note; d: it goes on with a handoff, and has the
/// notes of the session that wrote that.
library;

import 'dart:math';

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/audit/notes_backlog.dart';
import 'package:token_store/src/audit/notes_scan.dart';

const double _alike = 0.5;
const int _leastWords = 4;
const int _mostPictured = 2;

const int _leastLetters = 3;

final RegExp _letter = RegExp(r'[\p{L}\p{N}]', unicode: true);
final RegExp _number = RegExp(r'^\p{Nd}+$', unicode: true);
const Set<String> _stop = {
  ...{'the', 'and', 'for', 'that', 'this', 'with', 'you', 'are', 'not'},
  ...{'but', 'have', 'from', 'what', 'when', 'where', 'should', 'would'},
  ...{'can', 'will', 'just', 'all', 'any', 'its', 'into', 'also', 'then'},
  ...{'than', 'them', 'they', 'their', 'there', 'was', 'were', 'been'},
  ...{'being', 'lets', 'let', 'make', 'made', 'does', 'dont'},
};

/// The notes of a session, and the rule that found them.
typedef Link = ({List<String> notes, String rule});

final Map<int, bool> _isLetter = {};

bool _isInWord(int rune) =>
    rune >= 0x61 && rune <= 0x7a ||
    rune >= 0x30 && rune <= 0x39 ||
    rune >= 0x80 &&
        (_isLetter[rune] ??= _letter.hasMatch(String.fromCharCode(rune)));

/// The runs of three or more letters and digits in [text], which is in lower
/// case. By hand: the pattern took half of an audit, as prompts are long.
Iterable<String> _runs(String text) sync* {
  var (from, length) = (0, 0);
  final runes = text.runes.iterator;
  while (runes.moveNext()) {
    if (_isInWord(runes.current)) {
      if (length++ == 0) from = runes.rawIndex;
      continue;
    }
    if (length >= _leastLetters) yield text.substring(from, runes.rawIndex);
    length = 0;
  }
  if (length >= _leastLetters) yield text.substring(from);
}

/// The words in [text] that say something.
Set<String> contentWords(String text) => {
  for (final word in _runs(text.toLowerCase()).toSet())
    if (!_stop.contains(word) && !_number.hasMatch(word)) word,
};

/// The notes by word: only one that shares a word can be like a prompt.
class NoteIndex {
  /// Of these notes.
  new(this._notes) {
    for (final (at, note) in _notes.indexed) {
      _add(_bodies, _inBody, at, contentWords(note.body));
      final title = contentWords(note.title);
      _add(_titles, _inTitle, at, title.length < _leastWords ? {} : title);
    }
  }

  final List<Note> _notes;
  final List<int> _bodies = [];
  final List<int> _titles = [];
  final Map<String, List<int>> _inBody = {};
  final Map<String, List<int>> _inTitle = {};

  static void _add(
    List<int> sizes,
    Map<String, List<int>> index,
    int at,
    Set<String> words,
  ) {
    sizes.add(words.length);
    for (final word in words) {
      (index[word] ??= []).add(at);
    }
  }

  /// The id of the note that is most like [prompt], of two the newer; null
  /// when none is enough, or when [prompt] has too few words. The whole prompt
  /// goes against the text of a note, and its first line against the title.
  String? best(String prompt) {
    final words = contentWords(prompt);
    if (words.length < _leastWords) return null;
    final scores = <int, double>{};
    void score(
      Set<String> wanted,
      List<int> sizes,
      Map<String, List<int>> index,
    ) {
      final shared = <int, int>{};
      for (final word in wanted) {
        for (final at in index[word] ?? const <int>[]) {
          shared[at] = (shared[at] ?? 0) + 1;
        }
      }
      for (final MapEntry(key: at, value: count) in shared.entries) {
        final part = 2 * count / (wanted.length + sizes[at]);
        scores[at] = max(scores[at] ?? 0, part);
      }
    }

    score(words, _bodies, _inBody);
    final text = pythonStrip(prompt);
    if (text.isNotEmpty) {
      score(contentWords(pythonSplitLines(text).first), _titles, _inTitle);
    }
    if (scores.isEmpty) return null;
    final top = scores.entries.reduce((a, b) => _compare(b, a) > 0 ? b : a);
    return top.value < _alike ? null : _notes[top.key].id;
  }

  int _compare(MapEntry<int, double> a, MapEntry<int, double> b) {
    if (a.value != b.value) return a.value.compareTo(b.value);
    final (left, right) = (_notes[a.key], _notes[b.key]);
    final order = (left.updated ?? 0).compareTo(right.updated ?? 0);
    return order != 0 ? order : compareByCodePoint(left.id, right.id);
  }
}

/// The one id that starts with [token]; null without one or with more.
String? _resolve(String token, List<String> ids) {
  final start = token.toLowerCase();
  final found = ids.where((id) => id.toLowerCase().startsWith(start)).take(2);
  return found.length == 1 ? found.single : null;
}

/// The links of the sessions by id. They go by their start, so the one that
/// wrote a handoff comes before the one that goes on with it.
Map<String, Link> linksOf(Map<String, Facts> sessions, List<Note> notes) {
  final ids = [
    for (final note in notes)
      if (note.id.isNotEmpty) note.id,
  ];
  final known = ids.toSet();
  final index = NoteIndex(notes);
  final writers = <String, (double, String)>{};
  for (final MapEntry(key: id, value: facts) in sessions.entries) {
    for (final MapEntry(key: name, value: stamp) in facts.created.entries) {
      final held = writers[name];
      if (held == null ||
          stamp < held.$1 ||
          (stamp == held.$1 && compareByCodePoint(id, held.$2) < 0)) {
        writers[name] = (stamp, id);
      }
    }
  }
  final links = <String, Link>{};
  Link? linkOf(String id, Facts facts) {
    final claimed = {for (final token in facts.claims) ?_resolve(token, ids)};
    if (claimed.isNotEmpty) return (notes: claimed.toList(), rule: 'a');
    final pictured = facts.images.where(known.contains).toList();
    if (pictured.isNotEmpty && pictured.length <= _mostPictured) {
      return (notes: pictured, rule: 'b');
    }
    if (facts.handoff == null) {
      final alike = index.best(facts.firstPrompt);
      if (alike != null) return (notes: [alike], rule: 'c');
    }
    final writer = writers[facts.handoff ?? ''];
    if (writer == null || writer.$2 == id || writer.$1 > facts.start) {
      return null;
    }
    final inherited = links[writer.$2];
    return inherited == null ? null : (notes: inherited.notes, rule: 'd');
  }

  final order = sessions.keys.toList()
    ..sort((a, b) {
      final found = sessions[a]!.start.compareTo(sessions[b]!.start);
      return found != 0 ? found : compareByCodePoint(a, b);
    });
  for (final id in order) {
    if (linkOf(id, sessions[id]!) case final link?) links[id] = link;
  }
  return links;
}
