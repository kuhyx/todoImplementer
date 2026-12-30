"""A big `flutter test` starts from the pub packages an earlier green run compiled (1b05a45d)."""

from __future__ import annotations

import json
import os
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from runnerfakes import executable
from todoimpl.runner import buildlock, flutter_view, flutter_warm

# A fake flutter: logs the seed it finds in its build dir, runs a "compiler" that names it, writes its program.
FLUTTER = f"""#!{sys.executable}
import json, os, subprocess, sys
from pathlib import Path
config = os.environ.get("XDG_CONFIG_HOME")
build = Path(json.load(open(config + "/settings"))["build-dir"] if config else "build")
says = os.environ["PROBE_SAYS"]
fast = "--experimental-faster-testing" in sys.argv
seed = (build if fast else build / "test_cache" / build) / "abc.cache.dill.track.dill"
if not fast:
    seed = seed.absolute()
with open(os.environ["PROBE_LOG"], "a") as log:
    found = [seed.read_text(), seed.stat().st_mtime] if seed.exists() else None
    print(json.dumps(found), file=log)
subprocess.run([sys.executable, "-c", "import time; time.sleep(1.2)", "--initialize-from-dill", str(seed)])
program = build / "isolate_spawning_tester/child_test_isolate_spawner.dill" if fast else seed
program.parent.mkdir(parents=True, exist_ok=True)
program.write_text(f"compiled in {{os.getcwd()}}")
print(says)
sys.exit(says != "")
"""


def _package(at: Path, version: str = "1.2.3") -> Path:
    """Write a package of ten test files that uses one pub package and one next to it."""
    (at / "app/test").mkdir(parents=True)
    (at / ".git").mkdir()
    (at / "app/.dart_tool").mkdir()
    (at / "beside/lib").mkdir(parents=True)
    (at / "beside/lib/beside.dart").write_text("")
    packages = {
        "flutter": "file:///sdk/packages/flutter",
        "used": f"file:///cache/hosted/pub.dev/used-{version}",
        "beside": "../../beside",
        "app": "../",
    }
    config = {
        "packages": [{"name": name, "rootUri": root} for name, root in packages.items()],
        "pubCache": "file:///cache",
        "flutterRoot": "file:///sdk",
        "flutterVersion": "3.50.3",
    }
    (at / "app/pubspec.yaml").write_text("name: app\nversion: 1.0.0+1\n")
    (at / "app/.dart_tool/package_config.json").write_text(json.dumps(config))
    lines = "# buildlock: one-compile\n# buildlock: coverage-parts\n# buildlock: files-per-part=5\n"
    (at / "app/dart_test.yaml").write_text(lines)
    for n in range(10):
        (at / f"app/test/a{n}_test.dart").write_text("void main() {}\n")
    return at / "app"


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a dir for packages, with the fake flutter first on PATH."""
    (tmp_path / "fakebin").mkdir()
    executable(tmp_path / "fakebin/flutter", FLUTTER)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    return tmp_path


def _run(package: Path, *options: str, says: str = "") -> list[list | None]:
    """Run the package's tests through the wrapper; return the seed each compiler found: its text and its time."""
    shims = buildlock.ensure(buildlock.root())
    log = package.parent / "probe.log"
    log.unlink(missing_ok=True)
    env = {k: v for k, v in os.environ.items() if k != "TODOIMPL_BUILD_LOCK_HELD"}
    fakes = Path(os.environ["HOME"]).parent / "fakebin"
    env |= {"PATH": f"{shims}:{fakes}:{env['PATH']}", "PROBE_LOG": str(log), "PROBE_SAYS": says}
    env[buildlock.CARD_VAR] = "c"
    argv = ["flutter", "test", *options]
    done = subprocess.run(argv, cwd=package, env=env, check=False, capture_output=True, text=True, timeout=30)
    assert done.returncode == (says != ""), done.stderr
    return [json.loads(line) for line in log.read_text().splitlines()]


def _made(package: Path, *options: str) -> str:
    """Return what the fake flutter compiles in `package`: a faster run sees each repo at the same path."""
    seen = package if options else buildlock.root().resolve() / "flutter-view/repo/app"
    return f"compiled in {seen}"


def _kept() -> list[Path]:
    return list((buildlock.root() / flutter_warm.STORE).glob("*/*.dill"))


@pytest.mark.parametrize("options", [[], ["--coverage"]])
def test_1b05a45d_a_run_in_another_worktree_starts_from_what_a_green_one_compiled(
    home: Path, options: list[str]
) -> None:
    first, second = _package(home / "one"), _package(home / "two")
    assert _run(first, *options) == [None, None]
    assert [p.name for p in _kept()] == ["abc.cache.dill.track.dill"]
    own = (
        second.parent / "beside/lib/beside.dart"
    )  # the oldest file that may differ from the first worktree's
    os.utime(own, (1_700_000_000, 1_700_000_000))
    for text, when in _run(second, *options):
        assert text == _made(first, *options)
        # Older than every own file, so the compiler builds them all again; a faster run's compares the content.
        assert when == own.stat().st_mtime - 1 if options else when > own.stat().st_mtime
    left = list(second.glob("build/**/*.track.dill"))
    assert [p.read_text() for p in left] == [f"compiled in {second}"] * (2 if options else 0)  # flutter's own
    assert _kept()[0].read_text() == _made(first, *options)


def test_e9dfd767_parts_that_share_a_compiler_share_the_seed_of_a_coverage_run(home: Path) -> None:
    first, second = _package(home / "one"), _package(home / "two")
    for package in (first, second):
        lines = (package / "dart_test.yaml").read_text().replace("coverage-parts", "one-bundle-coverage")
        (package / "dart_test.yaml").write_text(lines)
    assert _run(first, "--coverage") == [None]
    assert [text for text, _ in _run(second)] == [f"compiled in {first}"]
    assert len(_kept()) == 1


def test_a_run_with_another_pub_package_or_mode_starts_from_nothing(home: Path) -> None:
    _run(_package(home / "one"), "--coverage")
    assert _run(_package(home / "two", version="1.2.4"), "--coverage") == [None, None]
    assert _run(home / "one/app") == [None, None]
    assert _run(home / "one/app", "--dart-define=A=1") == [None, None]
    assert len(_kept()) == 4


def test_1b05a45d_a_faster_run_with_another_pub_package_starts_from_the_seed_and_makes_it_anew(home: Path) -> None:
    first, second = _package(home / "one"), _package(home / "two", version="1.2.4")
    _run(first)
    (old,) = _kept()
    aged = "old".ljust(old.stat().st_size)  # (a seed that is smaller than the next program is made anew)
    old.write_text(aged)
    assert [text for text, _ in _run(first)] == [aged, aged]
    assert old.read_text() == aged  # the same packages
    assert [text for text, _ in _run(second)] == [aged, aged]
    assert _kept() == [old]
    assert old.read_text() == _made(second)
    old.write_text(aged)
    os.utime(old, (1_700_000_000, 1_700_000_000))
    assert [text for text, _ in _run(second)] == [aged, aged]
    assert old.read_text() == _made(second)  # it was over a day old


def test_1b05a45d_a_faster_run_sees_its_repo_and_packages_at_fixed_paths_and_prints_the_real_ones(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = _package(home / "one", version="1.2.4")
    view = buildlock.root().resolve() / "flutter-view"
    says = f"{view}/repo/app/test/a0_test.dart ../../packages/used/lib/used.dart {view}/packages/used/lib"
    spy = home / "spy.py"
    spy.write_text(
        "import json, os, pathlib\n"
        "config = json.load(open('.dart_tool/package_config.json'))\n"
        "print(json.dumps([os.getcwd(), os.environ['PWD'], {p['name']: p['rootUri'] for p in config['packages']},"
        " os.readlink('../../packages/used'), pathlib.Path('../beside/lib/beside.dart').exists()]))\n"
    )
    wrapper = Path(flutter_warm.__file__).with_name("flutter_view.py")
    buildlock.ensure(buildlock.root())
    beside = buildlock.root() / wrapper.name
    argv = [sys.executable, "-IS", str(beside), sys.executable, str(spy)]
    done = subprocess.run(argv, cwd=package, check=True, capture_output=True, text=True)
    where, pwd, roots, used, near = json.loads(done.stdout)
    assert where == pwd == f"{view}/repo/app"
    assert roots == {
        "flutter": "file:///sdk/packages/flutter",
        "used": f"file://{view}/packages/used",
        "beside": f"file://{view}/repo/beside",
        "app": f"file://{view}/repo/app",
    }
    assert used == "/cache/hosted/pub.dev/used-1.2.4"
    assert near
    assert list(view.iterdir()) == []  # nobody else sees it
    monkeypatch.chdir(package)
    here = runpy.run_path(str(beside))["View"]()
    real = "/cache/hosted/pub.dev/used-1.2.4/lib"
    assert here.real(says) == f"{package}/test/a0_test.dart {real}/used.dart {real}"


def test_a_faster_run_outside_a_repo_or_without_the_right_compiles_everything(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = _package(home / "one")
    (home / "one/.git").rmdir()
    assert _run(package) == _run(package) == [None, None]
    (home / "one/.git").mkdir()
    _run(package)
    assert len(_kept()) == 1
    monkeypatch.setattr(flutter_view, "View", _Refused)
    monkeypatch.chdir(package)
    assert flutter_view.view() is None
    without = flutter_warm.Seeds([Path("build")], ["--experimental-faster-testing"], [], fast=True)
    assert (without.before, without.home) == ([], None)


class _Refused:
    def works(self) -> bool:
        return False


def test_a_type_error_in_one_worktree_keeps_the_seed_of_all(home: Path) -> None:
    package = _package(home / "one")
    _run(package)
    _run(package, says="lib/a.dart:4:2: Error: Undefined name 'x'.")
    assert len(_kept()) == 1
    _run(package, "--coverage")
    _run(package, "--coverage", says="lib/a.dart:4:2: Error: Undefined name 'x'.")
    assert len(_kept()) == 1  # a coverage run's is dropped


def test_a_seed_is_dropped_when_a_run_from_it_does_not_compile(home: Path) -> None:
    package = _package(home / "one")
    _run(package)
    _run(package, says="00:01 +1 -1: one test [E]")
    assert len(_kept()) == 1
    assert None not in _run(package, says="Compilation failed for testPath=a_test.dart")
    assert _kept() == []
    assert _run(package) == [None, None]


@pytest.mark.parametrize(
    "says",
    [
        "00:01 +0 -1: Some tests failed.",
        "lib/a.dart:4:2: Error: Undefined name 'x'.\n00:01 +1 -1: Some tests failed.",
    ],
)
def test_a_run_that_did_not_compile_leaves_no_seed(home: Path, says: str) -> None:
    _run(_package(home / "one"), says=says)
    assert _kept() == []


def test_86319f68_a_failed_test_still_leaves_the_seed_of_a_faster_run(home: Path) -> None:
    package = _package(home / "one")
    _run(package, says="00:01 +92 ~1 -1: Some tests failed.")
    assert len(_kept()) == 1
    _run(package, "--coverage", says="00:01 +92 -1: Some tests failed.")
    assert len(_kept()) == 1  # a coverage run's parts keep theirs only when green


def test_flutters_own_file_stays(home: Path) -> None:
    package = _package(home / "one")
    _run(package)
    own = package / "build/abc.cache.dill.track.dill"  # a `flutter run` wrote it
    own.write_text("flutter's own")
    assert sorted(text for text, _ in _run(package)) == [_made(package), "flutter's own"]
    assert own.read_text() == "flutter's own"


def test_only_the_last_used_seeds_are_kept(home: Path) -> None:
    store = buildlock.root() / flutter_warm.STORE
    for n in range(flutter_warm.KEPT + 1):
        (store / str(n)).mkdir(parents=True)
        os.utime(store / str(n), (1_700_000_000 + n, 1_700_000_000 + n))
    _run(_package(home / "one"))
    assert len(list(store.iterdir())) == flutter_warm.KEPT
    assert not (store / "0").exists()
    assert not (store / "1").exists()
    assert len(_kept()) == 1


def test_a_package_without_a_full_config_compiles_as_before(home: Path) -> None:
    package = _package(home / "one")
    (package / ".dart_tool/package_config.json").write_text("{}")
    assert _run(package) == [None, None]
    shutil.rmtree(package / "build")
    assert _run(package) == [None, None]
    assert _kept() == []
