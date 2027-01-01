"""A no-limit step runs under capped.sh and `timeout`; past the limit it is cut and counts as slow."""

from __future__ import annotations

import os
import pwd
import subprocess
from pathlib import Path

import pytest
from runnerfakes import Env
from todoimpl.nolimit import steps, tickets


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


def test_aa9ef870_a_failure_named_above_the_tail_is_kept(world: Env) -> None:
    # live 2026-12-29: `make -k test web` went red in a pytest shard, then printed 500 green web tests
    says = "seq 1 9; echo 'ERROR tests/a.py::t1 - Failed: x'; echo 'make: *** [Makefile:9: test] Error 1'; seq 1 90"
    red = steps.run("nightly", f"{says}; echo 'FAILED tests/b.py::t2 - y'; exit 2", world.tmp)
    assert red.named.splitlines() == ["ERROR tests/a.py::t1 - Failed: x", "make: *** [Makefile:9: test] Error 1"]
    assert red.tail.splitlines()[-1] == "FAILED tests/b.py::t2 - y"  # in the tail: not named twice
    assert set(tickets.failures(red)) == {"tests/a.py::t1", "tests/b.py::t2"}
    many = steps.run("nightly", "seq -f 'FAILED t.py::t%g' 1 200; exit 1", world.tmp)
    assert len(many.named.splitlines()) == steps.NAMED_LINES


def test_a_step_stopped_by_a_sessions_time_cap_is_cut_not_red(world: Env) -> None:
    # live 2026-12-28: a night run started from a Claude session; capped.sh ended remont's suite at 60 s, exit 143
    says = f"echo '{steps.CAP_SAID}60s. Rule (kuhy): ...'; seq 1 5"
    cut = steps.run("nightly", f"echo started; {says}; exit 143", world.tmp, limit=2700)
    assert (cut.slow, cut.capped, cut.passed) == (True, True, False)
    assert steps.run("nightly", f"{says}; exit 0", world.tmp).passed
    red = steps.run("nightly", f"{says}; seq 1 20; exit 1", world.tmp)  # a test's own output, not the last words
    assert (red.exit_code, red.capped) == (1, False)
    assert not steps.run("gate", "sleep 30", world.tmp, limit=1).capped


def test_the_cap_script_still_says_what_a_cut_is_known_by() -> None:
    lib = Path(pwd.getpwuid(os.getuid()).pw_dir) / ".claude" / "hooks" / "lib" / "time_cap.sh"
    if not lib.is_file():
        pytest.skip("no time cap on this PC")
    said = subprocess.run(
        ["bash", "-c", 'source "$1"; time_cap_ladder 60 "this capped.sh job"', "_", str(lib)],
        capture_output=True, text=True, check=True,
    ).stdout.splitlines()  # fmt: skip
    assert steps.cap_cut(143, ["some output", *said])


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


def test_bba2f94b_each_worktrees_steps_have_a_memory_pool_of_their_own(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    # live: osm's coverage run was killed (exit -15) because other jobs filled the pool all runner steps shared
    pool = "echo $CLAUDE_CODE_SESSION_ID"
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    for name in ("osm-planner", "plainfix"):
        (world.tmp / name).mkdir()
    assert steps.run("gate", pool, world.tmp / "osm-planner").tail == "todoimplosmplanner"
    assert steps.run("gate", pool, world.tmp / "plainfix").tail == "todoimplplainfix"
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "abc")  # a session's own budget is never left
    assert steps.run("gate", pool, world.tmp / "plainfix").tail == "abc"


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


def test_d52a30df_a_listers_queue_note_is_never_one_of_its_commands(world: Env) -> None:
    # live 2027-01-01: "waiting for build lock held by x (flutter test)" ran as dufs-cloud's gate step, exit 2
    lister = "echo 'waiting for build lock held by x (flutter test)' >&2; echo 'true --one'; echo \"echo 'two  2'\""
    assert steps.run("gate-steps", lister, world.tmp, lists=True).tail == "true --one\necho 'two  2'"
    red = steps.run("gate-steps", "echo why >&2; exit 3", world.tmp, lists=True)
    assert (red.exit_code, "why" in red.tail) == (3, True)


def test_d52a30df_a_step_ended_from_outside_or_without_a_build_slot_says_nothing_about_the_repo(world: Env) -> None:
    assert steps.run("gate", "exit 75", world.tmp).stopped
    assert steps.Step("gate", "x", -15, "", 1.0).stopped
    assert not steps.run("gate", "exit 1", world.tmp).stopped
    assert not steps.Step("gate", "x", None, "", 60.0).stopped
