"""A big `flutter test` starts from the pub packages an earlier green run compiled (1b05a45d)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from runnerfakes import executable
from todoimpl.runner import buildlock, flutter_warm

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
        assert text == f"compiled in {first}"
        assert when == own.stat().st_mtime - 1  # so the compiler builds every one of them again
    left = list(second.glob("build/**/*.track.dill"))
    assert [p.read_text() for p in left] == [f"compiled in {second}"] * (2 if options else 0)  # flutter's own
    assert _kept()[0].read_text() == f"compiled in {first}"


def test_e9dfd767_parts_that_share_a_compiler_share_the_seed_of_a_coverage_run(home: Path) -> None:
    first, second = _package(home / "one"), _package(home / "two")
    for package in (first, second):
        lines = (package / "dart_test.yaml").read_text().replace("coverage-parts", "one-bundle-coverage")
        (package / "dart_test.yaml").write_text(lines)
    assert _run(first, "--coverage") == [None]
    assert [text for text, _ in _run(second)] == [f"compiled in {first}"]
    assert len(_kept()) == 1


def test_a_run_with_another_pub_package_or_mode_starts_from_nothing(home: Path) -> None:
    _run(_package(home / "one"))
    assert _run(_package(home / "two", version="1.2.4")) == [None, None]
    assert _run(home / "one/app", "--dart-define=A=1") == [None, None]
    assert _run(home / "one/app", "--coverage") == [None, None]
    assert len(_kept()) == 4


def test_a_seed_is_dropped_when_a_run_from_it_does_not_compile(home: Path) -> None:
    package = _package(home / "one")
    _run(package)
    _run(package, says="00:01 +1 -1: one test [E]")
    assert len(_kept()) == 1
    assert None not in _run(package, says="Compilation failed for testPath=a_test.dart")
    assert _kept() == []
    assert _run(package) == [None, None]


def test_a_red_run_leaves_no_seed(home: Path) -> None:
    _run(_package(home / "one"), says="00:01 +1 -1: one test [E]")
    assert _kept() == []


def test_flutters_own_file_stays(home: Path) -> None:
    package = _package(home / "one")
    _run(package)
    own = package / "build/abc.cache.dill.track.dill"  # a `flutter run` wrote it
    own.write_text("flutter's own")
    assert sorted(text for text, _ in _run(package)) == [f"compiled in {package}", "flutter's own"]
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
