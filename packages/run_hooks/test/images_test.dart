import 'dart:convert';
import 'dart:io';

import 'package:run_hooks/run_hooks.dart';
import 'package:test/test.dart';

void main() {
  late String folder;

  setUp(() {
    final made = Directory.systemTemp.createTempSync('images');
    addTearDown(() => made.deleteSync(recursive: true));
    folder = made.path;
  });

  String image(String name, String size) {
    final path = '$folder/$name';
    final made = Process.runSync('magick', ['-size', size, 'xc:red', path]);
    expect(made.exitCode, 0);
    return path;
  }

  Future<Map<String, Object?>?> read(String path) async {
    final input = {
      'tool_input': {'file_path': path, 'limit': 5},
    };
    final said = await runHook(
      'shrink_read',
      Stream.value(utf8.encode(jsonEncode(input))),
      {'TODOIMPL_SHRINK_DIR': '$folder/small'},
    );
    if (said == null) return null;
    final output = jsonDecode(said) as Map<String, Object?>;
    final inner = output['hookSpecificOutput']! as Map<String, Object?>;
    return inner['updatedInput']! as Map<String, Object?>;
  }

  test('a large image is read as a small copy, made once', () async {
    final path = image('Large.PNG', '2000x500');
    final input = (await read(path))!;
    expect(input['limit'], 5);
    final copy = input['file_path']! as String;
    final size = Process.runSync('magick', [
      ...['identify', '-format', '%w %h', copy],
    ]);
    expect(size.stdout, '1000 250');
    expect(await read(path), input);
    expect(Directory('$folder/small').listSync(), hasLength(1));
  });

  test('other files are read as they are', () async {
    expect(await read(image('small.png', '900x900')), null);
    final text = File('$folder/a.txt')..writeAsStringSync('x');
    expect(await read(text.path), null);
    expect(await read('$folder/none.png'), null);
    final broken = File('$folder/b.png')..writeAsStringSync('x');
    expect(await read(broken.path), null);
  }, testOn: 'linux');
}
