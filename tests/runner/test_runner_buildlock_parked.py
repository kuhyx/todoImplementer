"""Parked places: they survive `--queue`, keep their folder, block briefly; a capped scope parks early."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest
from test_runner_buildlock_cap import CAP, _holders, _run, _starts, env
from todoimpl.runner import buildlock, buildqueue

__all__ = ["env"]
# gate_cap.sh's slice: the wrapper never waits there (in_gate), so nothing can park; CI runs these
pytestmark = pytest.mark.skipif(
    "/gatecap.slice/" in Path("/proc/self/cgroup").read_text(), reason="a capped git hook skips the queue"
)


def _finish(tmp_path: Path, held: list[subprocess.Popen[bytes]]) -> None:
    for n in range(3):
        (tmp_path / f"go{n}").touch()
    assert [p.wait(timeout=20) for p in held] == [0, 0, 0]


def _park(env: dict[str, str], tmp_path: Path, arg: str = "W") -> Path:
    done, _ = _run(env, arg)
    assert done.returncode == 75
    return buildqueue.tickets(buildlock.root())[-1]


def test_looking_at_the_queue_keeps_a_parked_place(env: dict[str, str], tmp_path: Path) -> None:
    held = _holders(env, tmp_path)
    ticket = _park(env, tmp_path)
    wrapper = buildlock.root() / buildlock.WRAPPER
    subprocess.run([wrapper, "--queue"], env=env, capture_output=True, timeout=20, check=True)
    assert ticket.exists()
    _finish(tmp_path, held)


def test_the_same_command_in_another_folder_does_not_take_the_place(
    env: dict[str, str], tmp_path: Path
) -> None:
    for name in ("a", "b"):
        (tmp_path / name).mkdir()
    held = _holders(env, tmp_path)
    cargo = ["cargo", "W"]
    first = subprocess.run(cargo, env=env, cwd=tmp_path / "a", capture_output=True, timeout=30, check=False)
    other = subprocess.run(cargo, env=env, cwd=tmp_path / "b", capture_output=True, timeout=30, check=False)
    assert (first.returncode, other.returncode) == (75, 75)
    assert [p.name for p in buildqueue.tickets(buildlock.root())[3:]] == ["000000000004", "000000000005"]
    again = subprocess.run(cargo, env=env, cwd=tmp_path / "b", capture_output=True, timeout=30, check=False)
    assert again.returncode == 75
    assert len(buildqueue.tickets(buildlock.root())) == 5  # b took its own place, not a third one
    assert b"position 5 of 5" in again.stderr
    _finish(tmp_path, held)


def test_a_parked_place_holds_a_free_slot_only_briefly(env: dict[str, str], tmp_path: Path) -> None:
    held = _holders(env, tmp_path)
    ticket = _park(env, tmp_path)
    old = time.time() - buildqueue.HOLD - 1
    os.utime(ticket, (old, old))
    for n in range(3):
        (tmp_path / f"go{n}").touch()
    assert [p.wait(timeout=20) for p in held] == [0, 0, 0]
    one = {**env, buildlock.SLOTS_VAR: "1"}
    done, took = _run(one, "L")
    assert done.returncode == 0
    assert took < int(CAP)
    assert ticket.exists()  # still claimable until PARK


def test_the_boards_own_wait_passes_an_old_parked_place(env: dict[str, str], tmp_path: Path) -> None:
    held = _holders(env, tmp_path)
    ticket = _park(env, tmp_path)
    _finish(tmp_path, held)
    old = time.time() - buildqueue.HOLD - 1
    os.utime(ticket, (old, old))
    mine = buildlock.root() / buildqueue.QUEUE / "000000000009"
    mine.write_text(f"{os.getpid()} wait ? (check) since 2999-01-01 00:00:00\n")
    assert buildqueue._live_ahead(mine, set()) == []
    assert ticket.exists()


def test_a_time_capped_scope_parks_before_it_would_be_killed(env: dict[str, str], tmp_path: Path) -> None:
    held = _holders(env, tmp_path)
    scope = tmp_path / "scope"
    scope.write_text(f"{int(time.time()) - 39} 1min\n")  # 21 s left, 20 of them for the build: 1 s of wait
    done, took = _run({**env, buildlock.CAP_VAR: "20", "TODOIMPL_BUILD_SCOPE_FILE": str(scope)}, "W")
    assert done.returncode == 75
    assert took < 6
    assert "time cap" in done.stderr
    assert len(_starts(env)) == 3
    _finish(tmp_path, held)
