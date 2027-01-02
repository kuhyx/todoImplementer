import 'dart:io';

import 'package:board/src/watch/behind.dart';
import 'package:board/src/watch/pc.dart';
import 'package:board/src/watch/strays.dart';
import 'package:board/src/watch/walks.dart';
import 'package:test/test.dart';

import 'fake_pc.dart';

const String _terminal = '$kTerminals/run-p1-i1.scope';
const String _card = '$kSlice/tmux-spawn-1.scope';
const String _behind = 'todoimplbehind.slice';
const String _cards = '$kSlice/$kCardsBehind';
const String _builds = '$kSlice/todoimpl-builds';
const String _walks = '$kSlice/$kWalks';
const String _searches = '$kSlice/$kSearches';
const int _claude = 5;
const int _shell = 6;
const int _scan = 7;
const int _build = 99; // Of another session.
const int _browser = 50;
const int _page = 51;
const int _enough = 600; // Ticks: 2 CPUs for 3 s.
const int _much = 12000000; // Bytes: a walk reads so many in 3 s.

/// A terminal (4) with `claude` (5), which runs a shell (6), and that a scan
/// of all files (7). Process 2 is the systemd of kuhy.
FakePc _pc([String group = _terminal]) => FakePc.make()
  ..start(2, 1, 'systemd', group: 'init.scope')
  ..start(4, 1, '/usr/bin/zsh', group: group)
  ..start(_claude, 4, 'claude /', group: group)
  ..start(_shell, _claude, '/usr/bin/zsh', group: group)
  ..start(_scan, _shell, 'gitleaks /', group: group);

/// Starts a browser below [parent]: it gets a scope of its own.
void _browse(FakePc pc, int parent, [String flag = '--headless']) {
  const group =
      '$kTerminals/app-org.chromium.Chromium.slice/'
      'app-org.chromium.Chromium-$_browser.scope';
  pc
    ..start(_browser, parent, 'chromium $flag', group: group)
    ..start(_page, _browser, 'chromium --type=renderer', group: group);
}

void main() {
  group('behind the builds', () {
    late FakePc pc;
    late Behind behind;

    void use(String group) {
      pc = _pc(group);
      behind = Behind(pc);
    }

    /// Looks again; gives what went to [group].
    List<int> look({
      List<int> builds = const [_build],
      double after = 3,
      String group = _behind,
    }) {
      pc.time += after;
      pc.moved.clear();
      behind.look(builds.toSet());
      return [...?pc.moved[group]]..sort();
    }

    /// Lets [pid] compute for three looks; gives what the last one moved.
    List<int> busy(
      int pid,
      int parent, {
      List<int> builds = const [_build],
      String group = _behind,
    }) {
      var moved = <int>[];
      for (var step = 0; step < 3; step++) {
        pc.uses(pid, step * _enough, parent);
        moved = look(builds: builds, group: group);
      }
      return moved;
    }

    String file(String group, String name) =>
        pc.read('${pc.manager}/$group/$name');

    setUp(() => use(_terminal));

    test('a command that was busy in two windows goes with its shell', () {
      expect(look(), isEmpty); // Nobody knows yet how much it uses.
      pc.uses(_scan, _enough, _shell);
      expect(look(), isEmpty);
      pc.uses(_scan, 2 * _enough, _shell);
      expect(look(after: 1), isEmpty);
      expect(look(after: 2), [_shell, _scan]);
      expect(file(_behind, 'cpu.idle'), '1');
      expect(file(_behind, 'io.weight'), '1');
    });

    test('a little use, no build or one busy window moves nothing', () {
      look();
      pc.uses(_scan, _enough - 1, _shell);
      look();
      pc.uses(_scan, 2 * _enough - 2, _shell);
      expect(look(), isEmpty);
      pc.uses(_scan, 3 * _enough - 2, _shell);
      expect(look(), isEmpty); // One window.
      expect(look(), isEmpty);
      expect(busy(_scan, _shell, builds: []), isEmpty);
    });

    test('a terminal, a build and a session below a command stay', () {
      expect(busy(4, 1), isEmpty);
      pc
        ..start(8, _shell, 'claude', group: _terminal)
        ..start(9, _shell, 'go', group: _terminal);
      expect(busy(_scan, _shell, builds: [9]), [_shell, _scan]);
    });

    test('a program of his own stays', () {
      pc.start(20, 1, 'game', group: '$kTerminals/game.scope');
      expect(busy(20, 1), isEmpty);
    });

    test('what a command left running goes only when claude started it', () {
      pc
        ..start(40, 2, 'bash', group: _terminal)
        ..start(41, 40, 'godot', group: _terminal);
      expect(busy(41, 40), isEmpty);
      pc.write('${pc.proc}/40/environ', 'HOME=/h\x00CLAUDECODE=1\x00');
      behind = Behind(pc);
      expect(busy(41, 40), [40, 41]);
    });

    test('a build below a moved command goes home', () {
      pc
        ..start(30, _claude, 'sh', group: _behind)
        ..start(31, 30, 'sh', group: _behind);
      look(builds: [31]);
      expect(pc.moved, {
        _terminal: [31],
      });
    });

    test('a build whose home nobody knows leaves the idle class', () {
      for (final (pid, parent) in [(40, 2), (41, 40), (42, 41)]) {
        pc.start(pid, parent, 'sh', group: _cards);
      }
      expect(look(builds: [41, 42], group: _builds), [41, 42]);
      expect(File('${pc.manager}/$_builds/cpu.idle').existsSync(), isFalse);
    });

    test('a browser without a window counts for its command', () {
      _browse(pc, _scan);
      expect(busy(_page, _browser), [_shell, _scan, _browser, _page]);
    });

    test('a browser with a window stays', () {
      _browse(pc, _scan, '--new-window');
      expect(busy(_page, _browser), isEmpty);
    });

    test('a browser of a moved command follows at once', () {
      pc.start(30, _claude, 'node', group: _behind);
      _browse(pc, 30);
      expect(look(after: 1, builds: [_browser]), isEmpty);
      expect(look(after: 1), [_browser, _page]);
      pc.uses(_browser, 0, 1); // Another program started it.
      expect(look(after: 1), isEmpty);
    });

    test('a command of a card gets the limit of the side jobs', () {
      use(_card);
      expect(busy(_scan, _shell, group: _cards), [_shell, _scan]);
      expect(file(_cards, 'cpu.idle'), '1');
      expect(file(_cards, 'cpu.max'), '800000 100000');
    });

    test('loops left running count together and an idle server stays', () {
      use(_card);
      final loops = [for (var pid = 40; pid < 76; pid++) pid];
      for (final pid in [...loops, 80]) {
        pc.start(pid, 2, 'sh', group: _card);
      }
      var moved = <int>[];
      for (var step = 0; step < 3; step++) {
        for (final pid in loops) {
          pc.uses(pid, step * _enough ~/ 4, 2);
        }
        moved = look(group: _cards);
      }
      expect(moved, loops);
    });

    test('what two cards left running does not count together', () {
      use(_card);
      pc
        ..start(40, 2, 'sh', group: _card)
        ..start(41, 2, 'sh', group: '$kSlice/tmux-spawn-2.scope');
      for (var step = 0; step < 3; step++) {
        pc
          ..uses(40, step * _enough ~/ 2, 2)
          ..uses(41, step * _enough ~/ 2, 2);
        expect(look(group: _cards), isEmpty);
      }
    });

    test('a loop goes from the group of the walks, too', () {
      use(_card);
      pc
        ..start(40, 2, 'sh', group: _walks)
        ..tell(_card, 'cgroup.procs', '');
      expect(busy(40, 2, group: _cards), [40]);
    });

    test('a build, an emulator and another unit of a card stay', () {
      use(_card);
      pc
        ..start(40, 2, 'x', group: _card)
        ..start(41, 2, 'qemu-system-x86', group: _card)
        ..start(42, 2, 'x', group: '$kSlice/todoimpl-1.slice/turn.service');
      expect(busy(40, 2, builds: [40], group: _cards), isEmpty);
      expect(busy(41, 2, group: _cards), isEmpty);
      expect(busy(42, 2, group: _cards), isEmpty);
    });

    test('a build and an emulator below a moved loop go back', () {
      use(_card);
      pc.start(40, 2, 'sh', group: _card);
      busy(40, 2, group: _cards);
      pc
        ..tell(_cards, 'cgroup.procs', '40\n')
        ..start(42, 40, 'sh', group: _cards)
        ..start(43, 40, 'qemu-system-x86', group: _cards);
      expect(look(builds: [42], group: _card), [42, 43]);
    });

    test('a browser whose command has ended stays', () {
      use(_card);
      _browse(pc, 2);
      expect(busy(_page, _browser, group: _cards), isEmpty);
    });
  });

  group('walks', () {
    late FakePc pc;
    late Walks walks;

    Map<String, List<int>> look([List<int> builds = const []]) {
      pc.time += 3;
      pc.moved.clear();
      walks.look(builds.toSet());
      return pc.moved;
    }

    /// Lets [pid] read for three looks; gives what the last one moved.
    Map<String, List<int>> read(int pid, {List<int> builds = const []}) {
      for (var step = 0; step < 3; step++) {
        pc.reads(pid, step * _much);
        look(builds);
      }
      return pc.moved;
    }

    setUp(() {
      pc = _pc(_card)
        ..reads(_scan, 0)
        ..reads(_shell, 0);
      walks = Walks(pc);
    });

    test('one that read fast in two windows in a row moves', () {
      look();
      pc.reads(_scan, _much);
      expect(look(), isEmpty);
      pc
        ..reads(_scan, 2 * _much)
        ..time -= 2;
      expect(look(), isEmpty);
      pc.time -= 1;
      expect(look(), {
        _walks: [_scan],
      });
    });

    test('a shell whose build ended, a build and the session stay', () {
      look();
      pc.reads(_shell, 100 * _much);
      expect([look(), look()], everyElement(isEmpty));
      expect(read(_scan, builds: [_scan]), isEmpty);
      expect(read(_claude), isEmpty);
    });

    test('a build below a walk or a search goes back to its card', () {
      pc
        ..start(8, _shell, 'python3', group: _walks)
        ..start(9, 8, 'flutter', group: _walks)
        ..start(10, 1, 'flutter', group: _walks) // Its card is gone.
        ..start(11, _shell, 'bfs', group: _searches)
        ..start(12, 11, 'flutter', group: _searches);
      expect(look([9, 10, 12]), {
        _card: [9, 12],
      });
      expect(read(11), isEmpty);
    });

    test('only a search below his session goes, not his own find', () {
      pc
        ..start(20, 1, 'claude', group: _terminal)
        ..start(21, 20, '/usr/bin/zsh', group: _terminal)
        ..start(22, 21, 'bfs', group: _terminal)
        ..start(23, 1, 'find', group: _terminal)
        ..start(24, 21, 'python3', group: _terminal);
      expect(read(22), {
        _searches: [22],
      });
      expect(read(23), isEmpty);
      expect(read(24), isEmpty);
    });

    test('a group that cannot be made is no error', () {
      File('${pc.manager}/$_walks').writeAsStringSync('');
      expect(read(_scan), isEmpty);
    });
  });

  test('only the browser of a test whose flutter died is left', () {
    const mine = '--user-data-dir=/tmp/flutter_tools_chrome_device.X';
    final pc = _pc()
      ..start(30, 2, 'chromium --headless $mine', group: _terminal)
      ..start(31, 30, 'chromium --type=renderer', group: _terminal)
      ..start(32, 31, 'chromium --type=zygote', group: _terminal)
      ..start(33, _shell, 'chromium --headless $mine', group: _terminal)
      ..start(34, 2, 'chromium $mine', group: _terminal)
      ..start(35, 2, 'chromium --headless', group: _terminal);
    expect(leftBrowsers(pc), {30, 31, 32});
    stopLeftBrowsers(pc);
    expect(pc.signals, hasLength(3));
    expect(pc.signals, everyElement(predicate(_isKill)));
    // Chromium writes its own command as one text.
    pc.write('${pc.proc}/30/cmdline', '/usr/bin/chromium --headless $mine');
    expect(leftBrowsers(pc), {30, 31, 32});
  });
}

bool _isKill(Object? one) => one is (int, Object) && '${one.$2}' == 'SIGKILL';
