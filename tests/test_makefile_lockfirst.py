"""Heavy gate steps take the build lock before capped.sh starts its 60 s scope (T2417).

`capped.sh uv run pytest` started the 60 s scope, then queued on the build lock inside it: a test shard
waited 53 s and was killed after 5 s of work. The lock-taking tool (uv) must come first on the line.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(("var", "tool"), [("TESTCAP", "uv run")])
def test_t2417_the_lock_taking_tool_runs_before_the_capped_scope(var: str, tool: str) -> None:
    line = subprocess.run(
        ["make", "-s", "-C", str(ROOT), "--eval", "print-%: ; @echo $($*)", f"print-{var}", "CAP=CAPPED"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert line.startswith(tool)
    assert line.index(tool) < line.index("CAPPED")


@pytest.mark.parametrize("target", ["test-shard", "test-dir-chunk"])
def test_t2417_the_heavy_steps_use_the_lock_first_wrappers(target: str) -> None:
    recipe = (ROOT / "Makefile").read_text().split(f"\n{target}:\n", 1)[1].split("\n\n", 1)[0]
    assert "$(TESTCAP)" in recipe
    assert "$(CAP) uv" not in recipe


@pytest.mark.parametrize(("red", "ran"), [("none", ["0", "1", "2", "3"]), ("1", ["0", "1"])])
def test_the_app_suite_runs_as_four_capped_calls(tmp_path: Path, red: str, ran: list[str]) -> None:
    # One call for the whole suite was cut at 60 s (2026-12-30). A red shard ends the step red.
    shutil.copy(ROOT / "Makefile", tmp_path)
    (tmp_path / "app").mkdir()
    (tmp_path / "bin").mkdir()
    log = tmp_path / "log"
    for name, body in {
        "cap": f'echo cap >>"{log}"; exec "$@"',
        "flutter": f'echo "$PWD ${{*: -3}}" >>"{log}"; [[ "${{*: -1}}" != "{red}" ]]',
    }.items():
        (tmp_path / "bin" / name).write_text(f"#!/bin/bash\n{body}\n")
        (tmp_path / "bin" / name).chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}/bin:{os.environ['PATH']}"}
    done = subprocess.run(["make", "-s", "-C", str(tmp_path), "web-test", "CAP=cap"], env=env, check=False)
    assert (done.returncode == 0) == (red == "none")
    want = [line for s in ran for line in ("cap", f"{tmp_path}/app 4 --shard-index {s}")]
    assert log.read_text().splitlines() == want


def test_the_hook_before_a_chunk_takes_no_place_in_the_queue(tmp_path: Path) -> None:
    # `uv run python` queued: a chunk run again after the cap had lost the place of its pytest (2026-12-30).
    shutil.copy(ROOT / "Makefile", tmp_path)
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "deps_record.py").touch()
    (tmp_path / "bin").mkdir()
    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    log = tmp_path / "log"
    for tool in ("bin/uv", ".venv/bin/python"):
        (tmp_path / tool).write_text(f'#!/bin/bash\necho "{Path(tool).name} $*" >>"{log}"\n')
        (tmp_path / tool).chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}/bin:{os.environ['PATH']}"}
    make = ["make", "-s", "-C", str(tmp_path), "--eval", "hook: ; @$(DEPS_PTH)", "hook"]
    subprocess.run(make, env=env, check=True)
    assert log.read_text().splitlines() == ["uv sync --frozen --inexact -q", "python scripts/deps_record.py"]
