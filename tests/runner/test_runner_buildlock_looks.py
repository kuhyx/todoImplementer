"""A look at the queue starts no process per ticket for a waiter far from the front.

A hundred waiters each ran `flock` per ticket, `stat` per parked place and a subshell per ticket ahead, every
2 s: 5700 forks a second on kuhy's PC, more CPU than a build.
"""

from __future__ import annotations

import fcntl
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import IO

from todoimpl.runner import buildlock

QUEUE_SH = Path(buildlock.__file__).with_name("buildlock_queue.sh")
# one look of wait_turn, then give up; `ahead_grows` is what a subshell per ticket ran
LOOK = """
set -euo pipefail
HERE="$1" QUEUE="$1/build.queue" LOCK="$1/build.lock" HOLDER="$1/build.lock.holder" SLOTS=3 RECHECK=2 PARK=120
FLOCK="$1/bin/flock" WHAT="cargo build" CAP=0 DEADLINE=0 SAID=0 CARD=c
source "$2"
over_cap() { return 0; }
park() { echo "ahead=$AHEAD"; exit 0; }
ahead_grows() { echo "$1" >>"$HERE/grows"; echo 0; }
TICKET="$3"
wait_turn
"""


def _spy(root: Path, tool: str) -> None:
    spy = root / "bin" / tool
    spy.parent.mkdir(exist_ok=True)
    real = shutil.which(tool, path=os.defpath)  # not the flock shim: it asks PATH again and finds this spy
    spy.write_text(f'#!/bin/sh\necho "$@" >>"{root}/{tool}.log"\nexec {real} "$@"\n')
    spy.chmod(0o755)


def _ticket(root: Path, seq: int, state: str, pid: int) -> Path:
    path = root / "build.queue" / f"{seq:012d}"
    path.parent.mkdir(exist_ok=True)
    path.write_text(f"{pid} {state} c{seq} (cargo build) since {time.strftime('%F %T')}\n")
    return path


def _owned(root: Path, seq: int, state: str, open_files: list[IO[bytes]]) -> Path:
    """Return a ticket this test process holds, as a live waiter or build does."""
    path = _ticket(root, seq, state, os.getpid())
    handle = path.open("rb")
    fcntl.flock(handle, fcntl.LOCK_EX)
    open_files.append(handle)
    return path


def _look(root: Path, mine: Path) -> str:
    for tool in ("flock", "stat"):
        _spy(root, tool)
    env = {**os.environ, "PATH": f"{root / 'bin'}:{os.environ['PATH']}"}
    ask = ["bash", "-c", LOOK, "look", str(root), str(QUEUE_SH), str(mine)]
    return subprocess.run(ask, env=env, capture_output=True, text=True, timeout=30, check=True).stdout


def _calls(root: Path, name: str) -> list[str]:
    path = root / name
    return path.read_text().splitlines() if path.exists() else []


def test_a_far_waiter_starts_no_process_per_ticket(tmp_path: Path) -> None:
    open_files: list[IO[bytes]] = []
    _owned(tmp_path, 1, "held", open_files)
    for seq in range(2, 12):
        _owned(tmp_path, seq, "wait", open_files)
    for seq in range(12, 22):
        _ticket(tmp_path, seq, "parked", 1)
    mine = _owned(tmp_path, 22, "wait", open_files)
    assert _look(tmp_path, mine) == "ahead=21\n"
    assert _calls(tmp_path, "flock.log") == []
    assert len(_calls(tmp_path, "stat.log")) == 1  # one for all parked places
    assert _calls(tmp_path, "grows") == []
    for handle in open_files:
        handle.close()


def test_the_first_in_line_still_asks_what_those_ahead_take(tmp_path: Path) -> None:
    open_files: list[IO[bytes]] = []
    _owned(tmp_path, 1, "held", open_files)
    _owned(tmp_path, 2, "wait", open_files)
    mine = _owned(tmp_path, 3, "wait", open_files)
    _look(tmp_path, mine)  # it may break out instead of parking: memory decides
    assert len(_calls(tmp_path, "grows")) == 2
    for handle in open_files:
        handle.close()


def test_a_dead_ticket_still_goes(tmp_path: Path) -> None:
    open_files: list[IO[bytes]] = []
    gone = subprocess.Popen(["true"])
    gone.wait()
    dead = [_ticket(tmp_path, 1, "held", gone.pid), _ticket(tmp_path, 2, "wait", os.getpid())]
    for seq in range(3, 8):
        _owned(tmp_path, seq, "wait", open_files)
    mine = _owned(tmp_path, 8, "wait", open_files)
    assert _look(tmp_path, mine) == "ahead=5\n"
    assert not any(path.exists() for path in dead)  # a live pid without the file open is dead too
    for handle in open_files:
        handle.close()


def test_a_place_parked_again_within_a_look_is_not_dropped(tmp_path: Path) -> None:
    ticket = _ticket(tmp_path, 1, "parked", 1)
    ask = """
QUEUE="$1" PARK=120
source "$2"
MTIMES["$3"]=0
parked_ticket "$3" "$(<"$3")" && echo kept
"""
    args = [str(tmp_path / "build.queue"), str(QUEUE_SH.with_name("buildlock_tickets.sh")), str(ticket)]
    done = subprocess.run(["bash", "-c", ask, "ask", *args], capture_output=True, text=True, timeout=30, check=False)
    assert done.stdout == "kept\n"


def _blocks_on(root: Path, ahead: int, deadline: int = 0) -> tuple[str, str]:
    """Return the flock words and the ticket a waiter with a build and `ahead - 1` waiters ahead blocks on."""
    open_files: list[IO[bytes]] = []
    _owned(root, 1, "held", open_files)
    for seq in range(2, ahead + 1):
        _owned(root, seq, "wait", open_files)
    mine = _owned(root, ahead + 1, "wait", open_files)
    stubs = f"""DEADLINE={deadline}
over_cap() {{ return 1; }}
say_waiting() {{ :; }}
FLOCK=blocked
blocked() {{ echo "$1 $2 $(readlink "/proc/$$/fd/$3")"; exit 0; }}
"""
    script = LOOK.replace('TICKET="$3"', stubs + 'TICKET="$3"')
    ask = ["bash", "-c", script, "look", str(root), str(QUEUE_SH), str(mine)]
    done = subprocess.run(ask, capture_output=True, text=True, timeout=30, check=True)
    flag, seconds, target = done.stdout.split()
    for handle in open_files:
        handle.close()
    return f"{flag} {seconds}", Path(target).name


def test_a_waiter_near_the_front_blocks_on_the_build(tmp_path: Path) -> None:
    assert _blocks_on(tmp_path, 5) == ("-w 2", "000000000001")


def test_a_far_waiter_blocks_longer_on_the_waiter_ahead(tmp_path: Path) -> None:
    assert _blocks_on(tmp_path, 11) == ("-w 4", "000000000011")


def test_a_far_waiter_looks_again_within_fifteen_seconds(tmp_path: Path) -> None:
    assert _blocks_on(tmp_path, 60) == ("-w 15", "000000000060")


def test_a_far_waiter_does_not_block_past_its_call(tmp_path: Path) -> None:
    assert _blocks_on(tmp_path, 60, deadline=1)[0] == "-w 1"
