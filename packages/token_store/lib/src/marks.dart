/// Reads the marks from the records that are not the conversation.
///
/// A hook writes an `attachment`: `hook_success` for each run (the output of
/// SessionStart and UserPromptSubmit goes into the context),
/// `hook_additional_context` for the text that it added, without its command,
/// `hook_blocking_error` for a block, `hook_system_message` for the user only.
/// Of the other attachments those in [_injected] go into the prompt.
library;

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/classify.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// The marks that never are in the context, so nothing keeps them there.
const Set<String> kNotInContext = {
  'hook_msg', 'compaction', 'api_error', 'interrupt', //
};

/// Characters of a hook's text that are enough to know it again.
const int kSnippet = 40;

/// The hooks whose plain output goes into the context.
const Set<String> _injecting = {'SessionStart', 'UserPromptSubmit'};
const Set<String> _injected = {
  'nested_memory',
  'edited_text_file',
  'total_tokens_reminder',
  'skill_listing',
  'deferred_tools_delta',
  'mcp_instructions_delta',
  'agent_listing_delta',
  'queued_command',
  'task_reminder',
  'silent_turn_reminder',
  'file',
  'todo',
  'command_permissions',
};
const List<String> _scripts = ['.sh', '.py', '.js', '.ts', '.mjs'];

/// The use of a tool and the name of the hook: what joins a text to its run.
typedef HookKey = (String toolUse, String hook);

/// One mark, before it is a row.
class Found {
  /// A mark of this [kind] and [name].
  const new(
    this.kind,
    this.name, {
    this.detail = '',
    this.count = 1,
    this.tokens = 0,
    this.extra = 0,
    this.durationMs = 0,
    this.key = const ('', ''),
    this.text = '',
  });

  /// As `hook_run`, `attach`, `compaction`.
  final String kind;

  /// The hook, or the kind of attachment.
  final String name;

  /// The script of the hook, or a path.
  final String detail;

  /// How often.
  final int count;

  /// What it takes in the context.
  final int tokens;

  /// The tokens after a compaction.
  final int extra;

  /// How long it ran.
  final int durationMs;

  /// What joins a text to the run that made it.
  final HookKey key;

  /// The text of a hook.
  final String text;
}

/// The name of the script in the command of a hook, else its first characters.
String shortCommand(String command) {
  final words = wordsOf(command);
  for (final word in words) {
    if (_scripts.any(word.endsWith)) return baseName(word);
  }
  return firstOf(words.join(' '), kSnippet);
}

bool _isImage(Object? block) => block is Json && block['type'] == 'image';

/// The images in [content], and the JSON of the rest.
(int images, String rest) splitImages(Object? content) {
  if (content == null) return (0, '');
  if (content is! List<Object?>) return (0, pythonJsonEncode(content));
  return (
    content.where(_isImage).length,
    pythonJsonEncode([...content.where((block) => !_isImage(block))]),
  );
}

int _tokens(Object? text) => lengthOf(textOr(text)) ~/ kCharsPerToken;

List<Found> _hook(Json attachment) {
  final name = textOr(attachment['hookName']);
  final key = (textOr(attachment['toolUseID']), name);
  final content = attachment['content'];
  switch (attachment['type']) {
    case 'hook_success':
      final text = textOr(content);
      final isInjected =
          _injecting.contains(attachment['hookEvent']) &&
          !pythonStrip(text).startsWith('{');
      return [
        Found(
          'hook_run',
          name,
          detail: shortCommand(textOr(attachment['command'])),
          durationMs: wholeOf(attachment['durationMs']),
          tokens: isInjected ? _tokens(text) : 0,
          key: key,
          text: textOr(attachment['stdout']),
        ),
      ];
    case 'hook_additional_context':
      return [
        for (final item in content is List<Object?> ? content : [content])
          Found(
            'hook_context',
            name,
            tokens: _tokens(item),
            key: key,
            text: textOr(item),
          ),
      ];
    case 'hook_blocking_error':
      final raw = attachment['blockingError'];
      final error = raw is Json ? raw : {'blockingError': raw};
      return [
        Found(
          'hook_block',
          name,
          detail: shortCommand(textOr(error['command'])),
          tokens: _tokens(error['blockingError']),
        ),
      ];
    case 'hook_non_blocking_error':
      return [Found('hook_error', name, tokens: _tokens(content))];
    case 'hook_system_message':
      return [Found('hook_msg', name)];
  }
  return const [];
}

List<Found> _attachment(Json attachment) {
  final kind = textOr(attachment['type']);
  if (kind.startsWith('hook_')) return _hook(attachment);
  if (!_injected.contains(kind)) return const [];
  final rest = {...attachment}..remove('type');
  return [
    Found(
      'attach',
      kind,
      detail: firstOf(textOr(attachment['path']), kTargetChars),
      tokens: pythonJsonEncode(rest).length ~/ kCharsPerToken,
    ),
  ];
}

List<Found> _user(Json record) {
  final content = objectOf(record['message'])?['content'];
  final images = content is List<Object?> ? content.where(_isImage).length : 0;
  return [
    if (textOf(content).startsWith('[Request interrupted'))
      const Found('interrupt', 'user'),
    if (images > 0)
      Found('image', 'user', count: images, tokens: images * kImageTokens),
  ];
}

/// The marks in [record].
List<Found> marksOf(Json record) {
  switch (record['type']) {
    case 'attachment':
      final attachment = objectOf(record['attachment']);
      return attachment == null ? const [] : _attachment(attachment);
    case 'system' when record['subtype'] == 'compact_boundary':
      final meta = objectOf(record['compactMetadata']) ?? const {};
      return [
        Found(
          'compaction',
          textOr(meta['trigger'], 'manual'),
          tokens: wholeOf(meta['preTokens']),
          extra: wholeOf(meta['postTokens']),
          durationMs: wholeOf(meta['durationMs']),
        ),
      ];
    case 'user':
      return _user(record);
  }
  return const [];
}
