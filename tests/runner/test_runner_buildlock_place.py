"""A job of several builds queues once: its next build takes the place of the one before it."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from test_runner_buildlock_cap import _holders, _starts, _until, env
from todoimpl.runner import buildlock, buildqueue

if TYPE_CHECKING:
    from collections.abc import Iterator

__all__ = ["env"]
# gate_cap.sh's slice: the wrapper never waits there (in_gate), so nothing can queue; CI runs these
pytestmark = pytest.mark.skipif(
    "/gatecap.slice/" in Path("/proc/self/cgroup").read_text(), reason="a capped git hook skips the queue"
)
PLACE = "TODOIMPL_BUILD_PLACE"


class Line:
    """Three held builds (1 to 3), a job's first build (4) and two builds of others behind it (5 and 6)."""

    def __init__(self, env: dict[str, str], tmp_path: Path) -> None:
        self.tmp, self.file = tmp_path, tmp_path / "place"
        self.env = {**env, buildlock.CAP_VAR: "0"}
        self.procs = _holders(env, tmp_path)
        self.first = self.queue("J1", 4, **{PLACE: str(self.file)})
        self.since = self.ticket(4).split(" since ")[1]
        self.queue("L1", 5)
        self.queue("L2", 6)
        self.go("J1")

    def queue(self, arg: str, number: int, **more: str) -> subprocess.Popen[bytes]:
        """Start a build that must join the line with this number."""
        proc = subprocess.Popen(["cargo", arg], env={**self.env, "GO_FILE": str(self.tmp / f"go{arg}"), **more})
        self.procs.append(proc)
        root = buildlock.root()
        _until(lambda: proc.pid in {t.pid for t in buildqueue.listing(root)}, f"{arg} queueing")
        assert [t.seq for t in buildqueue.listing(root) if t.pid == proc.pid] == [number]
        return proc

    def ticket(self, number: int) -> str:
        return buildqueue.tickets(buildlock.root())[0].with_name(f"{number:012d}").read_text()

    def go(self, name: str) -> None:
        (self.tmp / f"go{name}").touch()

    def first_ends(self) -> None:
        """The job's first build gets its turn and ends; L1 takes the slot after it."""
        self.go("0")
        assert self.first.wait(timeout=20) == 0
        _until(lambda: "start L1" in _starts(self.env), "L1 starting")


@pytest.fixture
def line(env: dict[str, str], tmp_path: Path) -> Iterator[Line]:
    made = Line(env, tmp_path)
    yield made
    for name in ("0", "1", "2", "J1", "J2", "L1", "L2"):
        made.go(name)
    assert [p.wait(timeout=30) for p in made.procs] == [0] * len(made.procs)


def test_the_next_build_of_a_job_goes_before_those_that_came_after_the_job(line: Line) -> None:
    line.first_ends()
    line.queue("J2", 4, **{PLACE: str(line.file)})
    assert line.ticket(4).split(" since ")[1] == line.since  # the wait counts from the job's start
    line.go("1")
    _until(lambda: "start J2" in _starts(line.env), "the job's next build starting")
    time.sleep(0.5)
    assert "start L2" not in _starts(line.env)


def test_a_build_without_the_file_joins_at_the_back(line: Line) -> None:
    line.first_ends()
    line.queue("J2", 7)


def test_a_place_left_for_two_minutes_is_gone(line: Line) -> None:
    line.first_ends()
    then = time.time() - 121
    os.utime(line.file, (then, then))
    line.queue("J2", 7, **{PLACE: str(line.file)})


def test_a_place_another_build_has_by_now_is_not_taken_twice(line: Line) -> None:
    line.first_ends()
    number = f"{6:012d}"
    line.file.write_text(line.file.read_text().replace(f"{4:012d}", number))
    line.queue("J2", 7, **{PLACE: str(line.file)})


@pytest.mark.parametrize("junk", ["", "x\n", "/tmp/000000000002 2026-12-30T10:00:00\n"])
def test_a_file_that_names_no_place_in_this_line_is_ignored(line: Line, junk: str) -> None:
    line.first_ends()
    line.file.write_text(junk)
    line.queue("J2", 7, **{PLACE: str(line.file)})
