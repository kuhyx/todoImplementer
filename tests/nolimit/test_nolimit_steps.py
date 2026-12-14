"""A no-limit step runs under capped.sh and `timeout`; past the limit it is cut and counts as slow."""

from __future__ import annotations

import os
import pwd
from pathlib import Path

import pytest
from runnerfakes import Env
from todoimpl.nolimit import steps


def test_t2542_a_step_past_the_limit_is_cut_and_slow(world: Env) -> None:
    cut = steps.run("gate", "echo started; sleep 30", world.tmp, limit=1)
    assert cut.slow
    assert not cut.passed
    assert cut.seconds < 10
    assert "started" in cut.tail


def test_a_step_keeps_its_exit_and_tail(world: Env) -> None:
    ok = steps.run("test", "seq 1 100", world.tmp)
    assert ok.passed
    assert ok.tail.splitlines()[0] == "61"  # the last 40 lines
    red = steps.run("test", "echo boom >&2; exit 3", world.tmp, env={"X": "1"})
    assert (red.exit_code, red.tail, red.slow) == (3, "boom", False)


def test_a_quick_124_is_a_red_step_not_a_cut(world: Env) -> None:
    assert steps.run("test", "exit 124", world.tmp).exit_code == 124


def test_a_failed_plumbing_step_is_red() -> None:
    step = steps.failed("git", "git fetch", "no network")
    assert (step.passed, step.slow, step.tail) == (False, False, "no network")


def test_t2618_a_step_runs_at_the_gate_steps_cap_and_a_caller_env_wins(world: Env) -> None:
    # live C10: kcd2's suite took 14.2 s at capped.sh's 10 % CPU and 9.4 s at 20 %, the board gate's own cap
    done = steps.run("cap", "echo $CAP_CPU_PCT $CAP_MEM $EXTRA", world.tmp, {"EXTRA": "x"})
    assert done.tail == "20 4G x"
    assert steps.run("cap", "echo $CAP_MEM", world.tmp, {"CAP_MEM": "2G"}).tail == "2G"


def test_1a1eba56_a_step_finds_local_bin_tools_without_them_on_the_callers_path(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    # live: a runner started by hand from a shell without ~/.local/bin hit "ruff: command not found"
    home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    monkeypatch.setenv("PATH", f"{world.tmp}/first:/usr/bin")
    path = steps.step_env()["PATH"].split(":")
    assert path == [f"{world.tmp}/first", "/usr/bin", f"{home}/.local/bin", "/usr/local/bin"]
    full = f"{home}/.local/bin/:/usr/local/bin:/usr/bin"
    assert steps.tool_path(full) == full  # already there (a trailing slash too): nothing added
    assert steps.step_env({"PATH": "/x"})["PATH"] == "/x"  # a caller's PATH still wins
    done = steps.run("path", "echo $PATH", world.tmp)
    assert f"{home}/.local/bin" in done.tail.split(":")
