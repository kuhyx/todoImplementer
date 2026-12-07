"""[T2678] `ScheduleWakeup` does not exist in board sessions: no timer resumes a turn that ended on it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from test_runner_mcp import _peer_venv, worktree
from todoimpl.prompts import standing
from todoimpl.runner import claude, permissions, waitdeny
from todoimpl.runner.stream import Denial

if TYPE_CHECKING:
    from pathlib import Path

    from runnerfakes import Env

CALL = Denial(
    "ScheduleWakeup", "t1", {"delaySeconds": 270, "reason": "check"}, hook=False, message="no", terminal=True
)


def test_t2678_the_rule_is_always_there_with_or_without_the_peer_server() -> None:
    assert waitdeny.wakeup_rules() == ("ScheduleWakeup",)
    assert "ScheduleWakeup" not in waitdeny.rules()  # the peer-only rules stay the wait commands


def test_t2678_cli_turns_deny_it_without_the_peer_server(world: Env) -> None:
    inv = claude.build("implement", "go", worktree(world, None))
    assert "ScheduleWakeup" in inv.argv[list(inv.argv).index("--disallowedTools") :]


def test_t2678_cli_and_sdk_turns_deny_it_with_the_peer_server(world: Env) -> None:
    _peer_venv(world)
    inv = claude.build("implement", "go", worktree(world, None))
    assert "ScheduleWakeup" in inv.argv[list(inv.argv).index("--disallowedTools") :]
    assert "ScheduleWakeup" in claude.options("implement", "go", worktree(world, None)).deny


def test_t2678_the_sdk_options_carry_it_without_the_peer_server(world: Env) -> None:
    assert (
        "ScheduleWakeup" in claude.options("implement", "go", worktree(world, None)).deny
    )  # = disallowed_tools


def test_t2678_a_denied_call_is_a_hard_deny_the_gate_ignores(tmp_path: Path) -> None:
    assert waitdeny.is_wait(CALL)
    assert permissions.classify(CALL, tmp_path, tmp_path).ignore  # no rerun, no Needs you, no permission ask


def test_t2678_the_prompt_says_run_job_is_how_a_session_comes_back() -> None:
    assert "`ScheduleWakeup` does not exist" in standing.WAITS
    assert "`run_job` resumes you" in standing.WAITS
