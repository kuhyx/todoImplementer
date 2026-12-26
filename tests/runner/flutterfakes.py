"""A fake flutter and a package for the tests of flutter_parts.py and flutter_bundle.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from runnerfakes import executable
from todoimpl.runner import buildlock

# A fake flutter: logs argv and settings, prints its file count, fails on a bad_test.dart, and passes
# code that does not compile, as flutter's faster mode does.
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
if any("typo_test" in f for f in files):
    print("lib/a.dart:41:22: Error: A value of type 'String' can't be returned.", file=sys.stderr)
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


def put_files(package: Path, count: int, prefix: str = "ui/a") -> None:
    for n in range(count):
        (package / f"test/{prefix}{n:03}_test.dart").write_text("void main() {}\n")


def run(package: Path, *argv: str) -> tuple[subprocess.CompletedProcess[str], list[dict]]:
    shims = buildlock.ensure(buildlock.root())
    log = package.parent / "probe.log"
    log.unlink(missing_ok=True)
    env = {k: v for k, v in os.environ.items() if k != "TODOIMPL_BUILD_LOCK_HELD"}
    env |= {"PATH": f"{shims}:{package.parent / 'fakebin'}:{env['PATH']}", "PROBE_LOG": str(log)}
    env[buildlock.CARD_VAR] = "c"
    done = subprocess.run(argv, env=env, check=False, capture_output=True, text=True, timeout=30)
    return done, [json.loads(line) for line in log.read_text().splitlines()]
