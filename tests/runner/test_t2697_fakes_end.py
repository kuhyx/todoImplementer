"""T2697: a test's stand-in that waits for its test ends by itself, also when the test failed or was killed.

Eight fake `cargo`s of failed runs polled for a go file in a deleted folder from 2026-12-24 to 26: 0.3 of a core,
about 26,000 CPU s a day, more than any session of the board used.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest
from runnerfakes import executable, gated

TESTS = Path(__file__).resolve().parents[1]
WAIT = re.compile(r"(?<!`)\b(while|until) .*; do (sleep|:)")
TEXT_ONLY = {"test_runner_deadwait.py", "test_t2680_job_self_pgrep.py", Path(__file__).name}  # never run by a shell


@pytest.mark.parametrize("go", ["${GO_FILE:-}", "$GO_DIR/$1"])
def test_t2697_a_fake_whose_go_file_never_comes_ends_by_itself(tmp_path: Path, go: str) -> None:
    executable(tmp_path / "cargo", gated(go, end=True))
    gone = str(tmp_path / "gone")
    env = {**os.environ, "BUILD_LOG": str(tmp_path / "log"), "GO_FILE": gone, "GO_DIR": gone, "FAKE_MAX_S": "1"}
    subprocess.run([tmp_path / "cargo", "H"], env=env, timeout=20, check=True)
    assert (tmp_path / "log").read_text(encoding="utf-8") == "start H\nend H\n"


def test_t2697_every_wait_loop_of_a_stand_in_has_an_end() -> None:
    endless = [
        f"{path.relative_to(TESTS)}:{n}"
        for path in TESTS.rglob("*.py")
        if path.name not in TEXT_ONLY
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if WAIT.search(line) and "SECONDS" not in line
    ]
    assert endless == [], "a shell loop in a test needs an end: `&& ((SECONDS < 90))`"
