"""A check whose hook asks for its stamp runner gets it run, then runs once more (T2687, card 60efce36-0).

tutor's pytest hook failed every Ship rebase with "no pass stamp; ... repeat until done: <command>": the
rebase made a new tree and nothing ran the command, so 60efce36-16 stopped at "Checks went red after the
rebase on origin/main: pre-commit".
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from runnerfakes import executable
from todoimpl.runner import checks, stampheal

if TYPE_CHECKING:
    from pathlib import Path

    import pytest
    from runnerfakes import Env

HOOK = (
    "#!/bin/bash\n[[ -f stamp ]] && { echo 'pass stamp valid'; exit 0; }\n"
    "echo 'pytest-changed: no pass stamp; each call < 60 s, repeat until done: ./stamp.sh run'\nexit 1\n"
)


def _stamp(tmp_path: Path, calls_needed: int, last: int = 0) -> None:
    executable(
        tmp_path / "stamp.sh",
        f"#!/bin/bash\nn=$(( $(cat calls 2>/dev/null || echo 0) + 1 )); echo $n > calls; echo chunk $n\n"
        f"(( n < {calls_needed} )) && exit 75\n(( {last} )) && {{ echo 'chunk FAILED'; exit {last}; }}\n"
        "touch stamp\n",
    )


def test_t2687_the_asked_command_is_found() -> None:
    assert stampheal.asked("a\nx: no pass stamp; repeat until done: .venv/bin/python s.py run  \nb") == (
        ".venv/bin/python s.py run"
    )
    assert stampheal.asked("FAILED tests/test_a.py::test_b") is None


def test_t2687_the_stamp_runs_until_done_and_the_check_runs_again(world: Env, tmp_path: Path) -> None:
    executable(tmp_path / "hook.sh", HOOK)
    _stamp(tmp_path, 3)
    result = checks.run_check("pre-commit", "./hook.sh", tmp_path, tmp_path / "run", 60)
    assert result.passed, result.tail
    assert (tmp_path / "calls").read_text().strip() == "3"
    assert "pass stamp valid" in result.tail


def test_t2687_a_failing_stamp_leaves_the_check_red_with_its_output(world: Env, tmp_path: Path) -> None:
    executable(tmp_path / "hook.sh", HOOK)
    _stamp(tmp_path, 2, last=1)
    result = checks.run_check("pre-commit", "./hook.sh", tmp_path, tmp_path / "run", 60)
    assert not result.passed
    assert "chunk FAILED" in result.tail
    assert "ended with exit 1" in result.tail


def test_t2687_a_red_check_that_asks_for_nothing_is_not_rerun(world: Env, tmp_path: Path) -> None:
    executable(tmp_path / "hook.sh", "#!/bin/bash\necho run >> runs\nexit 1\n")
    assert not checks.run_check("pre-commit", "./hook.sh", tmp_path, tmp_path / "run", 60).passed
    assert (tmp_path / "runs").read_text().count("run") == 1


def test_t2687_the_runner_stops_after_its_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stampheal, "CALLS", 4)
    seen: list[str] = []

    def call(command: str, _limit: float) -> int:
        seen.append(command)
        return stampheal.MORE

    assert stampheal.run("x", call) == stampheal.MORE
    assert seen == ["x"] * 4
