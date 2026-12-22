import 'dart:js_interop';

@JS('window.open')
external JSObject? _open(String url, String target, String features);

/// Opens [url] in a new tab that cannot reach back into this page.
void openUrl(String url) => _open(url, '_blank', 'noopener');
