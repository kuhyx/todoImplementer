"""A big one-compile `flutter test` runs as several flutter runs side by side, reported as one (1b05a45d)."""

from __future__ import annotations

import fcntl
import os
import time
from pathlib import Path

import pytest
from flutterfakes import package, put_files, run  # noqa: F401 - package is a fixture
from todoimpl.runner import buildlock, buildroom, dartside, flutter_checked, flutter_parts, flutter_report


@pytest.mark.parametrize("reporter", ["--reporter=compact", "--reporter=failures-only"])
def test_a_big_suite_runs_in_parts_each_file_once_with_a_build_dir_each(package: Path, reporter: str) -> None:
    put_files(package, 2 * flutter_parts.FILES_PER_PART)
    done, runs = run(package, "flutter", "test", reporter)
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


def test_the_dart_program_runs_the_parts_when_it_is_built(tmp_path: Path) -> None:
    root, program = tmp_path / "root", Path.home() / dartside.BUILT / "session_tools/bundle/bin/flutter_run"
    assert f"parts=(/usr/bin/python3 -IS {root}/flutter_parts.py)" in _wrapper(root)
    program.parent.mkdir(parents=True)
    program.touch()
    assert f"parts=({program} parts {root})" in _wrapper(root)


def _wrapper(root: Path) -> str:
    buildlock.ensure(root)
    return (root / buildlock.WRAPPER).read_text()


def test_a_package_with_slow_files_asks_for_a_part_from_fewer_of_them(package: Path) -> None:
    put_files(package, 60)
    _, runs = run(package, "flutter", "test")
    assert len(runs) == 1
    (package / "dart_test.yaml").write_text("# buildlock: one-compile\n# buildlock: files-per-part=20\n")
    done, runs = run(package, "flutter", "test")
    assert sorted(len(r["files"]) for r in runs) == [20, 20, 20]
    assert "+60 ~3: All tests passed!" in done.stdout
    (package / "dart_test.yaml").write_text("# buildlock: one-compile\n# buildlock: files-per-part=0\n")
    _, runs = run(package, "flutter", "test")
    assert len(runs) == 1  # no such size: the usual one


@pytest.mark.parametrize(("room", "parts"), [(100_000, 4), (8_000, 3), (6_000, 2), (0, 2)])
def test_a_big_suite_starts_as_many_runs_as_memory_holds(package: Path, room: int, parts: int) -> None:
    Path(os.environ[flutter_parts.ROOM_VAR]).write_text(f"{room}\n")
    (package / "dart_test.yaml").write_text("# buildlock: one-compile\n# buildlock: files-per-part=5\n")
    put_files(package, 20)
    done, runs = run(package, "flutter", "test")
    assert done.returncode == 0
    assert len(runs) == parts
    assert sum(len(r["files"]) for r in runs) == 20


def test_a_suite_leaves_others_memory(package: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if "/gatecap.slice/" in Path("/proc/self/cgroup").read_text():
        pytest.skip("no queue")
    monkeypatch.setenv(buildlock.SLOTS_VAR, "3")
    Path(os.environ[flutter_parts.ROOM_VAR]).write_text("10600\n")
    (package / "dart_test.yaml").write_text("# buildlock: one-compile\n# buildlock: files-per-part=5\n")
    put_files(package, 20)
    (queue := buildlock.root() / "build.queue").mkdir(parents=True)
    with (queue / "01").open("w") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        print(f"{2**23} held c (cmake) since {time.strftime('%F %T')}", file=other, flush=True)
        assert len(run(package, "flutter", "test")[1]) == 3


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
    put_files(package, 2 * flutter_parts.FILES_PER_PART - 1)
    put_files(package, 1, "bad_test_bad_test")
    (package / "test/bad_test_bad_test000_test.dart").rename(package / "test/bad_test.dart")
    done, _ = run(package, "flutter", "test")
    assert done.returncode == 1
    assert "a failure [E]" in done.stdout
    assert f"+{2 * flutter_parts.FILES_PER_PART - 1} ~2 -1: Some tests failed." in done.stdout
    assert "All tests passed!" not in done.stdout


@pytest.mark.parametrize("argv", [("test/ui/a000_test.dart", "test/typo_test.dart"), ()], ids=["whole", "parts"])
def test_9174cc3b_code_that_does_not_compile_fails_the_run_though_flutter_says_it_passed(
    package: Path, argv: tuple[str, ...]
) -> None:
    put_files(package, 2 * flutter_parts.FILES_PER_PART)
    (package / "test/typo_test.dart").write_text("void main() {}\n")
    done, runs = run(package, "flutter", "test", *argv)
    assert len(runs) == (1 if argv else 2)
    assert done.returncode == 1
    assert "lib/a.dart:41:22: Error: " in done.stdout + done.stderr
    assert done.stdout.splitlines()[-1] == flutter_checked.SAYS


def test_9174cc3b_a_test_that_prints_a_compile_error_does_not_fail_a_run(package: Path) -> None:
    fake = package.parent / "fakebin/flutter"
    fake.write_text(fake.read_text().replace("import json, os, sys\n", "import json, os, sys\nprint('a.dart:1:2: Error: x')\n"))
    put_files(package, 3)
    assert run(package, "flutter", "test")[0].returncode == 0


def test_9174cc3b_the_check_of_one_run_does_not_count_as_a_run_in_parts(package: Path) -> None:
    fake = package.parent / "fakebin/flutter"
    room = f"import subprocess\nwith open({str(package / 'runs')!r}, 'w') as out: out.write(str(took(os.getppid())[1]))\n"
    probe = f"import sys; sys.path.insert(0, {str(Path(buildroom.__file__).parents[2])!r})\nfrom todoimpl.runner.buildroom import took\n"
    fake.write_text(fake.read_text().replace("import json, os, sys\n", "import json, os, sys\n" + probe + room))
    put_files(package, 3)
    assert run(package, "flutter", "test")[0].returncode == 0
    assert (package / "runs").read_text() == "0"


def test_a_small_suite_a_part_of_one_and_a_report_file_stay_onerun(package: Path) -> None:
    put_files(package, 2 * flutter_parts.FILES_PER_PART)
    put_files(package, 3, "b")
    for argv in (
        ("test/b000_test.dart", "test/b001_test.dart"),
        ("--file-reporter", "json:x.json"),
        ("-r", "json"),
        ("--reporter=json",),
        ("--coverage",),
        ("test/ui/a000_test.dart?line=3", "test/ui"),
    ):
        _, runs = run(package, "flutter", "test", *argv)
        assert len(runs) == 1, argv
        assert runs[0]["argv"][-len(argv) :] == list(argv)


def test_a_run_beside_another_one_takes_a_free_build_dir(package: Path) -> None:
    put_files(package, 3)
    _, alone = run(package, "flutter", "test")
    assert [r["settings"].get("build-dir") for r in alone] == [None]
    with (package / "build/part0.lock").open("w") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        _, small = run(package, "flutter", "test")
        put_files(package, 2 * flutter_parts.FILES_PER_PART)
        _, big = run(package, "flutter", "test")
    assert [r["settings"]["build-dir"] for r in small] == ["build/part1"]
    assert sorted(r["settings"]["build-dir"] for r in big) == ["build/part1", "build/part2"]


def test_an_option_value_is_no_path_and_browser_files_are_left_out(package: Path) -> None:
    put_files(package, 2 * flutter_parts.FILES_PER_PART)
    (package / "test/web_test.dart").write_text("@TestOn('browser')\nlibrary;\n")
    _, runs = run(package, "flutter", "test", "--name", "test", "test")
    assert len(runs) == 2
    assert all(r["argv"][r["argv"].index("--name") + 1] == "test" for r in runs)
    assert not any("web_test" in f for r in runs for f in r["files"])


def test_a3dc12da_browser_files_are_left_out_of_a_small_suite_too(package: Path) -> None:
    """kartka's two shards with such a file were red, though every test in them passed."""
    put_files(package, 3)
    (package / "test/web_test.dart").write_text("@TestOn('browser')\nlibrary;\n")
    for argv in ((), ("test",), ("--name", "test", "test")):
        _, runs = run(package, "flutter", "test", *argv)
        assert len(runs) == 1, argv
        assert len(runs[0]["files"]) == 3, argv
        assert not any("web_test" in f for f in runs[0]["files"]), argv


def test_no_test_in_any_part_is_flutters_own_exit_code(package: Path) -> None:
    put_files(package, 2 * flutter_parts.FILES_PER_PART)
    done, _ = run(package, "flutter", "test", "--name", "none")
    assert done.returncode == flutter_report.NO_TESTS


def test_pub_get_runs_once_before_the_parts_when_it_is_due(package: Path) -> None:
    put_files(package, 2 * flutter_parts.FILES_PER_PART)
    (package / ".dart_tool/package_config.json").unlink()
    _, runs = run(package, "flutter", "test")
    assert [r["argv"][:2] for r in runs][0] == ["pub", "get"]
    assert len(runs) == 3
