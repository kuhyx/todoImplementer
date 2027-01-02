"""Builds of one session share its 4 GB: one joins another only while both fit (d2c43923-1, 2027-01-01).

Three builds of one session held the three slots, filled `capped-<session>.slice` and read their files from the
disk again and again: 196 processes killed in 5 h, and each build on the PC waited for the disk.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from todoimpl.runner import buildlock, buildqueue, flutter_parts

QUEUE_SH = Path(buildqueue.__file__).with_name("buildlock_queue.sh")
MB = 1024 * 1024
USER = "/user.slice/user-1000.slice/user@1000.service"
AB, CD = (f"{USER}/capped.slice/capped-{name}.slice" for name in ("ab", "cd"))
SINCE = "since 2027-01-01 21:40:00"
GONE = 2**22 + 1  # above the kernel's highest pid: a build whose processes hold nothing


@pytest.fixture
def pc(tmp_path: Path) -> Path:
    """Give two sessions' slices of 4 GB, 600 MB of each in use."""
    for pool in (AB, CD):
        _use(tmp_path, pool, 600)
    return tmp_path


def _use(pc: Path, pool: str, used: int, cache: int = 0) -> None:
    where = pc / f"fs{pool}"
    where.mkdir(parents=True, exist_ok=True)
    (where / "memory.max").write_text(f"{4096 * MB}\n")
    (where / "memory.current").write_text(f"{(used + cache) * MB}\n")
    (where / "memory.stat").write_text(f"anon 1\ninactive_file {cache * MB}\nslab_reclaimable 0\n")


def _process(pc: Path, pid: int, group: str, session: str = "") -> None:
    where = pc / f"proc/{pid}"
    where.mkdir(parents=True)
    (where / "cgroup").write_text(f"0::{group}\n")
    (where / "environ").write_text(f"HOME=/x\0CLAUDE_CODE_SESSION_ID={session}\0")


def _bash(pc: Path, script: str) -> str:
    env = {k: v for k, v in os.environ.items() if k != flutter_parts.ROOM_VAR}
    env |= {"TODOIMPL_BUILD_CGROUP_ROOT": str(pc / "fs"), "TODOIMPL_BUILD_PROC": str(pc / "proc")}
    done = subprocess.run(
        ["bash", "-euc", f'source "{QUEUE_SH}"; {script}'], env=env, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _line(n: int, pid: int, state: str, command: str = "dart test test/a_test.dart") -> str:
    return f"'{n:012d} {pid} {state} card ({command}) {SINCE}'"


def _short(pc: Path, pool: str, *lines: str, command: str = "dart test") -> bool:
    return _bash(pc, f"pool_short '{pool}' '({command})' {' '.join(lines)} && echo short || echo room") == "short"


def test_a_ticket_names_the_slice_its_build_runs_in(pc: Path) -> None:
    _process(pc, 1, f"{AB}/capped-7-8.scope")
    _process(pc, 2, f"{USER}/app.slice/x.scope", "a-b")
    _process(pc, 3, f"{USER}/app.slice/x.scope", "a-b")
    ask = "pool_of {} '{} held card ({} test) since x'; echo \"$POOL\""
    assert _bash(pc, ask.format(1, 1, "flutter")) == AB
    assert _bash(pc, ask.format(2, 2, "capped.sh flutter")) == AB  # it waits outside the slice it will use
    assert not _bash(pc, ask.format(3, 3, "flutter"))  # no capped call: the PC's memory counts, as before
    assert not _bash(pc, ask.format(9, 9, "flutter"))  # it has ended


def test_a_session_gets_as_many_builds_as_its_memory_holds(pc: Path) -> None:
    for pid in (GONE, GONE + 1):
        _process(pc, pid, f"{AB}/capped-{pid}.scope")
    one, two = _line(1, GONE, "held"), _line(2, GONE + 1, "held")
    assert not _short(pc, AB)  # the only build always goes, so nothing starves
    _use(pc, AB, 4000)
    assert not _short(pc, AB, _line(1, GONE, "wait"))
    assert _short(pc, AB, one)
    _use(pc, AB, 600)
    assert not _short(pc, AB, one)
    assert _short(pc, AB, one, two)
    assert not _short(pc, CD, one, two)  # another session has its own memory
    assert not _short(pc, "", one, two)
    _use(pc, AB, 600, cache=3000)  # the kernel gives a cache nobody reads back
    assert not _short(pc, AB, one)


def test_two_flutter_builds_do_not_fit_in_one_session(pc: Path) -> None:
    """Two `flutter test` of one session took 4.1 GB and the kernel stopped both (replay, 2027-01-02)."""
    _process(pc, GONE, f"{AB}/capped-{GONE}.scope")
    flutter = _line(1, GONE, "held", "flutter test --no-pub test/sms")
    _use(pc, AB, 100)
    assert _short(pc, AB, flutter, command="flutter test test/b_test.dart")
    assert not _short(pc, CD, flutter, command="flutter test test/b_test.dart")
    assert not _short(pc, AB, command="flutter test test/b_test.dart")


def test_two_waiters_of_one_session_do_not_start_at_once(pc: Path) -> None:
    """A build ended, two that waited for it saw room, and the kernel stopped one (replay, 2027-01-02)."""
    _process(pc, GONE, f"{AB}/capped-{GONE}.scope")
    ahead = _line(1, GONE, "wait", "flutter test test/a_test.dart")
    ask = f"pool_short '{AB}' '(flutter test test/b_test.dart)' {ahead} && echo short || echo room"
    assert _bash(pc, ask) == "room"
    assert _bash(pc, f'POOL_COUNTS="held wait" {ask}') == "short"
    assert 'POOL_COUNTS="held wait" pool_short "$POOL"' in QUEUE_SH.read_text(encoding="utf-8")


def test_a_waiter_whose_own_session_is_full_keeps_nobody_else_back(pc: Path) -> None:
    _use(pc, AB, 3000)
    for pid, pool in ((GONE, AB), (11, AB), (12, AB), (13, CD)):
        _process(pc, pid, f"{pool}/capped-{pid}.scope")
    lines = [_line(1, GONE, "held"), _line(2, 11, "wait"), _line(3, 12, "wait"), _line(4, 13, "wait")]
    left = 'echo "$ahead"; for line in "${before[@]}"; do echo "${line%% *}"; done'
    ask = f"f() {{ local ahead=4; local -a before=({' '.join(lines)}); pass_short; {left}; }}; f"
    assert _bash(pc, ask).split() == ["2", "000000000001", "000000000004"]
    _use(pc, AB, 600)  # room again: their places count again
    assert _bash(pc, ask).split()[0] == "4"


def test_the_board_writes_the_rule_beside_the_wrapper() -> None:
    root = buildlock.root()
    buildlock.ensure(root)
    assert (root / buildlock.POOL_LIB).is_file()
