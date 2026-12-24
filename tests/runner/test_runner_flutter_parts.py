"""A big one-compile `flutter test` runs as several flutter runs side by side, reported as one (1b05a45d)."""

from __future__ import annotations

import fcntl
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from runnerfakes import executable
from todoimpl.runner import buildlock, flutter_parts

# A fake flutter: logs argv and settings, prints its file count, fails on a bad_test.dart.
FLUTTER = f"""#!{sys.executable}
import json, os, sys
files = [a for a in sys.argv if a.endswith("_test.dart")]
config = os.environ.get("XDG_CONFIG_HOME")
settings = json.load(open(config + "/settings")) if config else {{}}
with open(os.environ["PROBE_LOG"], "a") as log:
    print(json.dumps({{"argv": sys.argv[1:], "files": files, "settings": settings}}), file=log)
if "none" in sys.argv:
    print("No tests ran."); sys.exit(79)
bad = any("bad_test" in f for f in files)
for path in [a.partition("=")[2] for a in sys.argv if a.startswith("--coverage-path=")][-1:]:
    # one line that every part runs, and one of its own
    own = f"SF:lib/own{{os.path.basename(path)}}\\nDA:7,0\\nLF:1\\nLH:0\\nend_of_record\\n"
    open(path, "w").write(own + "SF:lib/all.dart\\nDA:3,2\\nDA:12,0\\nLF:2\\nLH:1\\nend_of_record\\n")
print("00:01 +1: ran" + (" a failure [E]" if bad else ""))
# The compact reporter names the skipped ones: "All other tests passed!", padded to the terminal's width.
good = "All other tests passed!   " if "--reporter=compact" in sys.argv else "All tests passed!"
at = "" if "--reporter=failures-only" in sys.argv else "00:02 "
print(f"{{at}}+{{len(files) - bad}} ~1{{' -1' if bad else ''}}: " + ("Some tests failed." if bad else good))
sys.exit(bad)
"""


@pytest.fixture
def package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a package that asks for one compile, with an up-to-date `pub get` and no test yet."""
    found = tmp_path / "package"
    (found / "test/ui").mkdir(parents=True)
    (found / ".dart_tool").mkdir()
    (found / "dart_test.yaml").write_text("# buildlock: one-compile\n")
    (found / "pubspec.yaml").write_text("")
    (found / ".dart_tool/package_config.json").write_text("{}")
    (tmp_path / "fakebin").mkdir()
    executable(tmp_path / "fakebin/flutter", FLUTTER)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home/.config/flutter").mkdir(parents=True)
    (tmp_path / "home/.config/flutter/settings").write_text('{"enable-web": true}')
    monkeypatch.chdir(found)
    return found


def _files(package: Path, count: int, prefix: str = "ui/a") -> None:
    for n in range(count):
        (package / f"test/{prefix}{n:03}_test.dart").write_text("void main() {}\n")


def _run(package: Path, *argv: str) -> tuple[subprocess.CompletedProcess[str], list[dict]]:
    shims = buildlock.ensure(buildlock.root())
    log = package.parent / "probe.log"
    log.unlink(missing_ok=True)
    env = {k: v for k, v in os.environ.items() if k != "TODOIMPL_BUILD_LOCK_HELD"}
    env |= {"PATH": f"{shims}:{package.parent / 'fakebin'}:{env['PATH']}", "PROBE_LOG": str(log)}
    env[buildlock.CARD_VAR] = "c"
    done = subprocess.run(argv, env=env, check=False, capture_output=True, text=True, timeout=30)
    return done, [json.loads(line) for line in log.read_text().splitlines()]


@pytest.mark.parametrize("reporter", ["--reporter=compact", "--reporter=failures-only"])
def test_a_big_suite_runs_in_parts_each_file_once_with_a_build_dir_each(package: Path, reporter: str) -> None:
    _files(package, 2 * flutter_parts.FILES_PER_PART)
    done, runs = _run(package, "flutter", "test", reporter)
    assert done.returncode == 0
    assert len(runs) == 2
    assert sorted(f for r in runs for f in r["files"]) == sorted(
        str(f.relative_to(package)) for f in package.rglob("*_test.dart")
    )
    assert all({"--experimental-faster-testing", reporter} <= set(r["argv"]) for r in runs)
    dirs = sorted((r["settings"].get("build-dir", ""), r["settings"].get("enable-web")) for r in runs)
    assert dirs == [("", None), ("build/part1", True)]
    assert f"+{2 * flutter_parts.FILES_PER_PART} ~2: All tests passed!" in done.stdout
    assert done.stdout.count("All tests passed!") == 1
    assert "All other tests passed!" not in done.stdout


def test_a_package_with_slow_files_asks_for_a_part_from_fewer_of_them(package: Path) -> None:
    _files(package, 60)
    _, runs = _run(package, "flutter", "test")
    assert len(runs) == 1
    (package / "dart_test.yaml").write_text("# buildlock: one-compile\n# buildlock: files-per-part=20\n")
    done, runs = _run(package, "flutter", "test")
    assert sorted(len(r["files"]) for r in runs) == [20, 20, 20]
    assert "+60 ~3: All tests passed!" in done.stdout
    (package / "dart_test.yaml").write_text("# buildlock: one-compile\n# buildlock: files-per-part=0\n")
    _, runs = _run(package, "flutter", "test")
    assert len(runs) == 1  # no such size: the usual one


@pytest.mark.parametrize(("room", "parts"), [(100_000, 4), (8_000, 3), (6_000, 2), (0, 2)])
def test_a_big_suite_starts_as_many_runs_as_memory_holds(package: Path, room: int, parts: int) -> None:
    Path(os.environ[flutter_parts.ROOM_VAR]).write_text(f"{room}\n")
    (package / "dart_test.yaml").write_text("# buildlock: one-compile\n# buildlock: files-per-part=5\n")
    _files(package, 20)
    done, runs = _run(package, "flutter", "test")
    assert done.returncode == 0
    assert len(runs) == parts
    assert sum(len(r["files"]) for r in runs) == 20


def test_a_suite_leaves_others_memory(package: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if "/gatecap.slice/" in Path("/proc/self/cgroup").read_text():
        pytest.skip("no queue")
    monkeypatch.setenv(buildlock.SLOTS_VAR, "3")
    Path(os.environ[flutter_parts.ROOM_VAR]).write_text("10600\n")
    (package / "dart_test.yaml").write_text("# buildlock: one-compile\n# buildlock: files-per-part=5\n")
    _files(package, 20)
    (queue := buildlock.root() / "build.queue").mkdir(parents=True)
    with (queue / "01").open("w") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        print(f"{2**23} held c (cmake) since {time.strftime('%F %T')}", file=other, flush=True)
        assert len(_run(package, "flutter", "test")[1]) == 3


def test_931dbccf_files_that_wait_in_real_time_are_spread_over_the_parts(tmp_path: Path) -> None:
    files = [tmp_path / f"f{n:02}_test.dart" for n in range(12)]
    for n, file in enumerate(files):
        file.write_text("await tester.runAsync(() async {});\n" * (4 if n % 4 == 1 else 0))
    dealt = flutter_parts._share(files, 4)
    assert sorted(f for part in dealt for f in part) == files
    assert max(sum(f in files[1::4] for f in part) for part in dealt) == 1  # in turn: all three in one part
    assert all(part == sorted(part) for part in dealt)


def test_ee631500_long_files_are_spread_even_when_one_file_waits(tmp_path: Path) -> None:
    # By the `runAsync` calls alone, todo-app's three parts took 6, 28 and 32 s.
    files = [tmp_path / f"a{n}_test.dart" for n in range(9)]
    for n, file in enumerate(files):
        file.write_text("await tester.runAsync(f);" if n == 0 else "expect(1, 1);\n" * (200 if n < 3 else 50))
    dealt = [sorted(int(f.name[1]) for f in part) for part in flutter_parts._share(files, 2)]
    # The one wait weighs as much as 145 lines.
    assert [sum({0: 145, 1: 200, 2: 200}.get(n, 50) for n in part) for part in dealt] == [445, 400]


def test_a_failure_in_one_part_fails_the_run_and_is_shown(package: Path) -> None:
    _files(package, 2 * flutter_parts.FILES_PER_PART - 1)
    _files(package, 1, "bad_test_bad_test")
    (package / "test/bad_test_bad_test000_test.dart").rename(package / "test/bad_test.dart")
    done, _ = _run(package, "flutter", "test")
    assert done.returncode == 1
    assert "a failure [E]" in done.stdout
    assert f"+{2 * flutter_parts.FILES_PER_PART - 1} ~2 -1: Some tests failed." in done.stdout
    assert "All tests passed!" not in done.stdout


def test_a_small_suite_a_part_of_one_and_a_report_file_stay_one_run(package: Path) -> None:
    _files(package, 2 * flutter_parts.FILES_PER_PART)
    _files(package, 3, "b")
    for argv in (
        ("test/b000_test.dart", "test/b001_test.dart"),
        ("--file-reporter", "json:x.json"),
        ("-r", "json"),
        ("--reporter=json",),
        ("--coverage",),
        ("test/ui/a000_test.dart?line=3", "test/ui"),
    ):
        _, runs = _run(package, "flutter", "test", *argv)
        assert len(runs) == 1, argv
        assert runs[0]["argv"][-len(argv) :] == list(argv)


def test_a_run_beside_another_one_takes_a_free_build_dir(package: Path) -> None:
    _files(package, 3)
    _, alone = _run(package, "flutter", "test")
    assert [r["settings"].get("build-dir") for r in alone] == [None]
    with (package / "build/part0.lock").open("w") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        _, small = _run(package, "flutter", "test")
        _files(package, 2 * flutter_parts.FILES_PER_PART)
        _, big = _run(package, "flutter", "test")
    assert [r["settings"]["build-dir"] for r in small] == ["build/part1"]
    assert sorted(r["settings"]["build-dir"] for r in big) == ["build/part1", "build/part2"]


def test_an_option_value_is_no_path_and_browser_files_are_left_out(package: Path) -> None:
    _files(package, 2 * flutter_parts.FILES_PER_PART)
    (package / "test/web_test.dart").write_text("@TestOn('browser')\nlibrary;\n")
    _, runs = _run(package, "flutter", "test", "--name", "test", "test")
    assert len(runs) == 2
    assert all(r["argv"][r["argv"].index("--name") + 1] == "test" for r in runs)
    assert not any("web_test" in f for r in runs for f in r["files"])


def test_no_test_in_any_part_is_flutters_own_exit_code(package: Path) -> None:
    _files(package, 2 * flutter_parts.FILES_PER_PART)
    done, _ = _run(package, "flutter", "test", "--name", "none")
    assert done.returncode == flutter_parts.NO_TESTS


def test_pub_get_runs_once_before_the_parts_when_it_is_due(package: Path) -> None:
    _files(package, 2 * flutter_parts.FILES_PER_PART)
    (package / ".dart_tool/package_config.json").unlink()
    _, runs = _run(package, "flutter", "test")
    assert [r["argv"][:2] for r in runs][0] == ["pub", "get"]
    assert len(runs) == 3


def test_a_coverage_run_compiles_one_file_that_calls_every_test_file(package: Path) -> None:
    _files(package, 3)
    argv = ("flutter", "test", "--coverage", "--coverage-path", "coverage/x.info", "test/ui")
    _, plain = _run(package, *argv)
    assert plain[0]["argv"][-1] == "test/ui"  # the package did not ask for it
    (package / "dart_test.yaml").write_text("# buildlock: one-bundle-coverage\n")
    (package / "coverage").mkdir()
    (package / "coverage/x.info").write_text("")  # an option's value, though the path exists
    _, runs = _run(package, *argv)
    assert len(runs) == 1
    assert runs[0]["argv"][-4:-1] == ["--coverage", "--coverage-path", "coverage/x.info"]
    assert "--experimental-faster-testing" not in runs[0]["argv"]
    bundle = package / runs[0]["files"][0]
    text = bundle.read_text()
    for n in range(3):
        assert f"import '../../../test/ui/a{n:03}_test.dart' as t{n};" in text
        assert f"group('test/ui/a{n:03}_test.dart', t{n}.main);" in text
    assert (bundle.parent / "../../../test/ui/a000_test.dart").resolve().exists()


@pytest.mark.parametrize("text", ["@Tags(['slow'])\nlibrary;\n", "@TestOn('linux')\nlibrary;\n", "matchesGoldenFile('a.png');\n", None])
def test_a_file_a_bundle_would_change_keeps_the_plain_coverage_run(package: Path, text: str | None) -> None:
    (package / "dart_test.yaml").write_text("# buildlock: one-bundle-coverage\n")
    _files(package, 3)
    if text is None:  # a second config, for some of the files only
        (package / "test/flutter_test_config.dart").write_text("")
        (package / "test/ui/flutter_test_config.dart").write_text("")
        (package / "test/other_test.dart").write_text("void main() {}\n")
    else:
        (package / "test/other_test.dart").write_text(text)
    _, runs = _run(package, "flutter", "test", "--coverage")
    assert [r["argv"][-1] for r in runs] == ["--coverage"]


def test_a_bundle_runs_inside_the_config_its_files_share(package: Path) -> None:
    (package / "dart_test.yaml").write_text("# buildlock: one-bundle-coverage\n")
    _files(package, 3)
    (package / "test/ui/a000_test.dart").write_text("@TestOn('vm')\nlibrary;\n\nvoid main() {}\n")
    (package / "test/flutter_test_config.dart").write_text("")
    _, runs = _run(package, "flutter", "test", "--coverage")
    text = (package / runs[0]["files"][0]).read_text()
    assert "import '../../../test/flutter_test_config.dart' as config;" in text
    assert "Future<void> main() => config.testExecutable(() {\n  group(" in text
    assert text.endswith("});\n")


@pytest.mark.parametrize("asked", [[], ["--coverage-path", "out/x.info"], ["--coverage-path=out/x.info"]])
def test_a_big_coverage_run_adds_up_the_counts_of_its_parts(package: Path, asked: list[str]) -> None:
    (package / "dart_test.yaml").write_text("# buildlock: one-bundle-coverage\n")
    _files(package, 2 * flutter_parts.FILES_PER_PART)
    done, runs = _run(package, "flutter", "test", "--coverage", *asked)
    assert done.returncode == 0
    assert len(runs) == 2
    called = "".join((package / f).read_text() for r in runs for f in r["files"])
    for n in range(2 * flutter_parts.FILES_PER_PART):
        assert called.count(f"group('test/ui/a{n:03}_test.dart'") == 1
    written = (package / ("out/x.info" if asked else "coverage/lcov.info")).read_text()
    assert "SF:lib/all.dart\nDA:3,4\nDA:12,0\nLF:2\nLH:1\nend_of_record\n" in written
    assert written.count("SF:lib/own") == 2
    assert written.count("SF:lib/all.dart") == 1


def test_a_branch_coverage_run_stays_one_program(package: Path) -> None:
    (package / "dart_test.yaml").write_text("# buildlock: one-bundle-coverage\n")
    _files(package, 2 * flutter_parts.FILES_PER_PART)
    _, runs = _run(package, "flutter", "test", "--coverage", "--branch-coverage")
    assert len(runs) == 1
    assert len(runs[0]["files"]) == 1


def test_coverage_parts_keep_each_file_its_own_program(package: Path) -> None:
    (package / "dart_test.yaml").write_text("# buildlock: coverage-parts\n")
    _files(package, 2 * flutter_parts.FILES_PER_PART)
    done, runs = _run(package, "flutter", "test", "--coverage")
    assert done.returncode == 0
    assert "--experimental-faster-testing" not in runs[0]["argv"]
    assert sorted(f for r in runs for f in r["files"]) == [f"test/ui/a{n:03}_test.dart" for n in range(80)]
    assert len(runs) == 2
    assert "SF:lib/all.dart\nDA:3,4\n" in (package / "coverage/lcov.info").read_text()
    _, runs = _run(package, "flutter", "test", "--coverage", "test/ui/a000_test.dart")
    assert [r["files"] for r in runs] == [["test/ui/a000_test.dart"]]
