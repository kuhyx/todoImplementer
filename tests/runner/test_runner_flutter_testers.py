"""A big suite of the faster mode: one flutter compiles it, several testers run the one program (1b05a45d)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from runnerfakes import executable
from todoimpl.runner import buildlock, flutter_testers, flutter_view, flutter_warm

SEED = "abc.cache.dill.track.dill"
SLOW = "import time; time.sleep(0.8)"
# As flutter's faster mode: it writes its own program, compiles the tests, then that program, then starts the tester.
FLUTTER = f"""#!{sys.executable}
import json, os, subprocess, sys, time
from pathlib import Path
config = os.environ.get("XDG_CONFIG_HOME")
build = Path(json.load(open(config + "/settings"))["build-dir"] if config else "build")
files = [Path(a).absolute().as_uri() + "?" for a in sys.argv if a.endswith("_test.dart")]
at = build / "isolate_spawning_tester"
at.mkdir(parents=True, exist_ok=True)
root = at / "root_test_isolate_spawner.dart"
root.write_text(os.environ["PROBE_ROOT"])
seeds = []
def compile(text, to):
    seed = build / "{SEED}"
    time.sleep(0.3)  # the compiler starts
    seeds.append(seed.read_text() if seed.exists() else None)
    subprocess.run([sys.executable, "-c", "{SLOW}", "--initialize-from-dill", str(seed)])
    to.write_text(text())
compile(lambda: "tests of " + os.environ["PROBE_NAME"], at / "child_test_isolate_spawner.dill")
compile(root.read_text, at / "root_test_isolate_spawner.dill")
with open(os.environ["PROBE_LOG"], "a") as log:
    print(json.dumps({{"seeds": seeds, "files": len(files)}}), file=log)
tester = os.environ["PROBE_SDK"] + "/{flutter_view.ENGINE}/flutter_tester"
sys.exit(1 if subprocess.run([tester, *files, str(at / "root_test_isolate_spawner.dill")]).returncode else 0)
"""
TESTER = f"""#!{sys.executable}
import json, os, sys
from pathlib import Path
from urllib.parse import unquote, urlparse
files = [unquote(urlparse(f).path) for f in sys.argv[1:-1]]
if mine := os.environ.get("{flutter_testers.MINE}"):
    wanted = Path(mine).read_text().splitlines()
    assert set(wanted) <= set(files)
    files = wanted
with open(os.environ["PROBE_LOG"], "a") as log:
    print(json.dumps({{"ran": [Path(f).name for f in files], "real": Path(__file__).name}}), file=log)
bad = any("bad" in f for f in files)
print("ran " + files[0])
print(f"00:02 +{{len(files) - bad}}{{' -1' if bad else ''}}: " + ("Some tests failed." if bad else "All tests passed!"))
sys.exit(bad)
"""
ROOT = f"{flutter_testers.IMPORT}void main() {{\n      {flutter_testers.ASKS}\n}}\n"


@pytest.fixture
def package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a package of ten test files in a repo, with a fake flutter and SDK."""
    (tmp_path / "fakebin").mkdir()
    executable(tmp_path / "fakebin/flutter", FLUTTER)
    engine = tmp_path / "sdk" / flutter_view.ENGINE
    engine.mkdir(parents=True)
    executable(engine / "flutter_tester", TESTER)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    app = tmp_path / "repo/app"
    (app / "test").mkdir(parents=True)
    (app / ".dart_tool").mkdir()
    (tmp_path / "repo/.git").mkdir()
    config = {
        "packages": [{"name": "app", "rootUri": "../"}, {"name": "used", "rootUri": "file:///cache/used-1"}],
        "pubCache": "file:///cache",
        "flutterRoot": (tmp_path / "sdk").as_uri(),
        "flutterVersion": "3.50.3",
    }
    (app / "pubspec.yaml").write_text("name: app\n")
    (app / ".dart_tool/package_config.json").write_text(json.dumps(config))
    (app / "dart_test.yaml").write_text("# buildlock: one-compile\n# buildlock: files-per-part=5\n")
    for n in range(10):
        (app / f"test/a{n}_test.dart").write_text("void main() {}\n")
    return app


def _run(package: Path, *options: str, root: str = ROOT, name: str = "one") -> tuple[str, int, list[dict]]:
    """Run the package's tests through the wrapper; return what it printed, its exit code and the fakes' notes."""
    shims = buildlock.ensure(buildlock.root())
    top = package.parents[1]
    log = top / "probe.log"
    log.unlink(missing_ok=True)
    env = {k: v for k, v in os.environ.items() if k != "TODOIMPL_BUILD_LOCK_HELD"}
    env |= {"PATH": f"{shims}:{top / 'fakebin'}:{env['PATH']}", "PROBE_LOG": str(log), "PROBE_ROOT": root}
    env |= {"PROBE_SDK": str(top / "sdk"), "PROBE_NAME": name, buildlock.CARD_VAR: "c"}
    argv = ["flutter", "test", *options]
    done = subprocess.run(argv, cwd=package, env=env, check=False, capture_output=True, text=True, timeout=30)
    assert "Traceback" not in done.stderr, done.stderr
    return done.stdout, done.returncode, [json.loads(line) for line in log.read_text().splitlines()]


def test_1b05a45d_one_flutter_compiles_and_each_tester_runs_its_share(package: Path) -> None:
    out, code, (flutter, *testers) = _run(package)
    assert code == 0, out
    assert flutter == {"seeds": [None, None], "files": 10}
    assert len(testers) == 2
    assert sorted(sum((t["ran"] for t in testers), [])) == [f"a{n}_test.dart" for n in range(10)]
    assert "+10: All tests passed! (2 parts side by side)" in out
    assert f"ran {package}/test/a" in out  # the real paths


def test_1b05a45d_both_compiles_of_the_next_run_start_from_a_seed_of_their_own(package: Path) -> None:
    _run(package)
    _, code, (flutter, *_rest) = _run(package, name="one again")
    assert code == 0
    tests, starter = flutter["seeds"]
    assert tests == "tests of one"
    assert flutter_testers.MINE in starter
    assert not (package / "build" / SEED).exists()  # flutter's own runs do not find it


def test_1b05a45d_a_bigger_program_is_the_next_seed_and_a_smaller_one_is_not(package: Path) -> None:
    _run(package, name="a few files")
    _run(package, name="every file there is in this suite")
    (kept,) = (buildlock.root() / flutter_warm.STORE).glob("*/*.dill")
    assert kept.read_text() == "tests of every file there is in this suite"
    _run(package, name="a few files")
    assert kept.read_text() == "tests of every file there is in this suite"


def test_a_red_test_in_one_share_fails_the_run_and_is_counted(package: Path) -> None:
    (package / "test/bad_test.dart").write_text("void main() {}\n")
    out, code, (_flutter, *testers) = _run(package)
    assert code == 1
    assert len(testers) == 2
    assert "+10 -1: Some tests failed. (2 parts side by side)" in out


@pytest.mark.parametrize("root", [ROOT.replace("paths;", "all;"), ROOT.replace("dart:ffi", "dart:io")])
def test_another_flutters_program_runs_whole_in_one_tester(package: Path, root: str) -> None:
    out, code, (_flutter, *testers) = _run(package, root=root)
    assert code == 0
    assert [len(t["ran"]) for t in testers] == [10]
    assert "+10: All tests passed!" in out


def test_the_sdks_own_tester_stays_where_it_is(package: Path) -> None:
    tester = package.parents[1] / "sdk" / flutter_view.ENGINE / "flutter_tester"
    _run(package)
    assert tester.read_text() == TESTER
