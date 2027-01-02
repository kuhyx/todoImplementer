/// Tables in markdown.
library;

String _row(Iterable<String> cells) => '| ${cells.join(' | ')} |';

/// The lines of a table with these [headers] over the [rows].
List<String> tableOf(List<String> headers, Iterable<List<String>> rows) => [
  _row(headers),
  '|${'---|' * headers.length}',
  ...rows.map(_row),
];
