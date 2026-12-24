"""T2683: a waiter of a higher-priority card goes ahead of lower-priority waiters in the build queue.

Live (2026-12-07): kuhy's high cards (ab42e0a7-0, d3142f69-0) crawled through APK builds behind low automatic
cards, since the queue went in strict arrival order. Now a waiter counts as ahead every held ticket and every
waiter of a higher rank (high 0, medium 1, low 2; then arrival); a waiter that waited `AGED` s ranks as high.
The rank comes from `<run>/priority`, which the board writes; Python and the wrapper share the protocol.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from runnerfakes import executable
from todoimpl.repotask import files
from todoimpl.runner import bgwait, buildlock, buildqueue

if TYPE_CHECKING:
    from collections.abc import Iterator

GATED = (
    '#!/bin/bash\necho "start $1" >> "$BUILD_LOG"\n'
    'while [[ -n "${GO_FILE:-}" && ! -e "$GO_FILE" ]]; do sleep 0.02; done\necho "end $1" >> "$BUILD_LOG"\n'
)
OLD = "2026-01-01 00:00:00"  # a `since` long past the aging window


@pytest.fixture
def world(tmp_path: Path) -> dict[str, str]:
    shims = buildlock.ensure(buildlock.root())
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    executable(fakebin / "cmake", GATED)
    path = f"{shims}:{fakebin}:{os.environ['PATH']}"
    return {**os.environ, "PATH": path, "BUILD_LOG": str(tmp_path / "builds.log")}


def _level(card: str, level: str) -> None:
    run = buildlock.root() / card
    run.mkdir(parents=True, exist_ok=True)
    buildqueue.write_level(run, level)


def _log(env: dict[str, str]) -> list[str]:
    path = Path(env["BUILD_LOG"])
    return path.read_text().splitlines() if path.exists() else []


def _starts(env: dict[str, str]) -> list[str]:
    return [line for line in _log(env) if line.startswith("start")]


def _until(check: object, what: str) -> None:
    deadline = time.monotonic() + 20
    while not callable(check) or not check():
        assert time.monotonic() < deadline, f"{what} never happened"
        time.sleep(0.02)


def _start(env: dict[str, str], name: str, tmp_path: Path, **extra: str) -> subprocess.Popen[bytes]:
    err = (tmp_path / f"{name}.err").open("w")
    return subprocess.Popen(["cmake", name], env={**env, buildlock.CARD_VAR: name, **extra}, stderr=err)


def _queue_up(env: dict[str, str], tmp_path: Path, names: list[str]) -> list[subprocess.Popen[bytes]]:
    procs = []
    for name in names:
        proc = _start(env, name, tmp_path)
        procs.append(proc)
        _until(lambda p=proc.pid: p in bgwait.queued(buildlock.root()), f"{name} queueing")
    return procs


@contextlib.contextmanager
def _ticket(name: str, text: str) -> Iterator[None]:
    """Hold a live ticket in the test itself: a waiter that never builds while the block runs."""
    queue = buildlock.root() / buildqueue.QUEUE
    queue.mkdir(parents=True, exist_ok=True)
    with (queue / name).open("w") as fh:
        fh.write(text)
        fh.flush()
        fcntl.flock(fh, fcntl.LOCK_EX)
        yield


def test_t2683_waiters_go_by_priority_then_arrival_and_the_holder_is_never_cut(
    world: dict[str, str], tmp_path: Path
) -> None:
    for card, level in (("L1-0", "low"), ("M1-0", "medium"), ("Hi1-0", "high"), ("Hi2-0", "high")):
        _level(card, level)
    go = tmp_path / "go"
    holder = _start({**world, "GO_FILE": str(go)}, "LOWHOLD-0", tmp_path)
    _until(lambda: "start LOWHOLD-0" in _log(world), "the low holder starting")
    names = ["L1-0", "M1-0", "Hi1-0", "U1-0", "Hi2-0"]  # U1-0 has no priority file: medium
    procs = _queue_up(world, tmp_path, names)
    time.sleep(0.3)
    assert _starts(world) == ["start LOWHOLD-0"]  # nobody cut the low build that holds the slot
    go.touch()
    for proc in [holder, *procs]:
        assert proc.wait(timeout=45) == 0
    assert _starts(world) == [
        "start LOWHOLD-0", "start Hi1-0", "start Hi2-0", "start M1-0", "start U1-0", "start L1-0",
    ]  # fmt: skip
    assert not list(buildqueue.tickets(buildlock.root()))


def test_t2683_a_low_waiter_that_waited_long_counts_as_high(world: dict[str, str], tmp_path: Path) -> None:
    _level("Hi1-0", "high")
    _level("L1-0", "low")
    go = tmp_path / "go"
    holder = _start({**world, "GO_FILE": str(go)}, "H-0", tmp_path)
    _until(lambda: "start H-0" in _log(world), "start H-0")
    with _ticket("000000000050", f"1 wait L1-0 (cmake L1-0) since {OLD}\n"):
        (high,) = _queue_up(world, tmp_path, ["Hi1-0"])  # its ticket number comes after the aged one
        go.touch()
        assert holder.wait(timeout=30) == 0
        time.sleep(2.5)  # several looks: the aged low waiter is ahead of it all along
        assert "start Hi1-0" not in _log(world)
    assert high.wait(timeout=30) == 0
    assert "start Hi1-0" in _log(world)


def test_t2683_a_fresh_low_waiter_is_passed_by_a_later_high_one(
    world: dict[str, str], tmp_path: Path
) -> None:
    _level("Hi1-0", "high")
    _level("L1-0", "low")
    now = time.strftime(buildqueue.SINCE)
    with _ticket("000000000050", f"1 wait L1-0 (cmake L1-0) since {now}\n"):
        proc = _start(world, "Hi1-0", tmp_path)
        assert proc.wait(timeout=30) == 0
    assert _starts(world) == ["start Hi1-0"]


def test_t2683_a_parked_place_taken_back_keeps_its_wait_start(world: dict[str, str], tmp_path: Path) -> None:
    go = tmp_path / "go"
    holder = _start({**world, "GO_FILE": str(go)}, "H-0", tmp_path)
    _until(lambda: "start H-0" in _log(world), "start H-0")
    capped = {**world, buildlock.CAP_VAR: "1"}
    queue = buildlock.root() / buildqueue.QUEUE

    def parked() -> str:
        found = [t for t in queue.glob("[0-9]*") if " parked L1-0 " in t.read_text()]
        return found[0].read_text() if found else ""

    assert _start(capped, "L1-0", tmp_path).wait(timeout=20) == 75
    first = parked().partition(" since ")[2]
    time.sleep(1.1)  # a new `since` would differ by now
    # It takes the place back, then parks it again.
    assert _start(capped, "L1-0", tmp_path).wait(timeout=20) == 75
    assert parked().partition(" since ")[2] == first
    go.touch()
    assert holder.wait(timeout=20) == 0


def test_the_live_pages_build_goes_before_every_waiter_but_cuts_no_build(
    world: dict[str, str], tmp_path: Path
) -> None:
    """Live (2026-12-24): a deploy's page stood behind 58 test runs, over an hour."""
    _level("Hi1-0", "high")
    go = tmp_path / "go"
    holder = _start({**world, "GO_FILE": str(go)}, "H-0", tmp_path)
    _until(lambda: "start H-0" in _log(world), "start H-0")
    with _ticket("000000000050", f"1 wait L1-0 (cmake L1-0) since {OLD}\n"):  # aged: it ranks as high too
        (high,) = _queue_up(world, tmp_path, ["Hi1-0"])
        (page,) = _queue_up({**world, "TODOIMPL_BUILD_FIRST": "1"}, tmp_path, ["PAGE-0"])
        time.sleep(0.3)
        assert _starts(world) == ["start H-0"]  # the running build is not cut
        go.touch()
        assert holder.wait(timeout=30) == 0
        assert page.wait(timeout=30) == 0
        assert _starts(world) == ["start H-0", "start PAGE-0"]
    assert high.wait(timeout=30) == 0


def _ahead(names: dict[str, str], mine: str) -> list[str]:
    """Return the ticket names `_live_ahead` puts before `mine` (each named ticket held live by the test)."""
    queue = buildlock.root() / buildqueue.QUEUE
    with contextlib.ExitStack() as stack:
        for name, text in names.items():
            stack.enter_context(_ticket(name, text))
        return [p.name for p in buildqueue._live_ahead(queue / mine, set())]


def test_t2683_python_counts_held_tickets_and_higher_or_earlier_waiters() -> None:
    _level("hi-0", "high")
    _level("lo-0", "low")
    now = time.strftime(buildqueue.SINCE)
    tickets = {
        "000000000001": f"1 held lo-0 (cmake a) since {now}\n",
        "000000000002": f"2 wait lo-0 (cmake b) since {OLD}\n",  # aged: counts as high
        "000000000003": f"3 wait me-0 (cmake c) since {now}\n",
        "000000000004": f"4 wait hi-0 (cmake d) since {now}\n",
        "000000000005": f"5 wait lo-0 (cmake e) since {now}\n",
    }
    # The high waiter: the aged low one (high now, and first) and the held one.
    assert _ahead(tickets, "000000000004") == ["000000000002", "000000000001"]
    # The medium waiter (no priority file): both that rank as high, then the held one; never the fresh low.
    assert _ahead(tickets, "000000000003") == ["000000000002", "000000000004", "000000000001"]
    # The fresh low waiter: everyone but itself, the held one last.
    assert _ahead(tickets, "000000000005") == [
        "000000000002", "000000000004", "000000000003", "000000000001",
    ]  # fmt: skip
    # The aged one: only the held build, which is never cut.
    assert _ahead(tickets, "000000000002") == ["000000000001"]


def test_t2683_a_board_check_goes_by_priority_too(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(buildqueue, "RECHECK", 0.1)
    _level("hi-0", "high")
    _level("lo-0", "low")
    _level("lo2-0", "low")
    now = time.strftime(buildqueue.SINCE)
    done: list[str] = []
    with _ticket("000000000007", f"7 wait lo-0 (cmake x) since {now}\n"):
        with buildlock.held("hi-0", "make test", 0):
            done.append("high")  # the earlier low waiter does not hold the high check up
        thread = threading.Thread(target=_check, args=("lo2-0", done))
        thread.start()
        time.sleep(0.6)
        assert done == ["high"]  # a low check still waits behind the earlier low waiter
    thread.join(10)
    assert done == ["high", "lo2-0"]


def _check(card: str, done: list[str]) -> None:
    with buildlock.held(card, "make test", 0):
        done.append(card)


def test_t2683_the_board_writes_the_level_where_the_queue_reads_it() -> None:
    root = buildlock.root()
    run = root / "ab42e0a7-0"
    child = run / buildqueue.CHILDREN / "ab42e0a7-3"
    child.mkdir(parents=True)
    assert buildqueue.level(root, "ab42e0a7-0") == "medium"  # nothing written yet
    (run / files.PRIORITY).write_text(json.dumps({"priority": "high", "lane": "kuhy", "error_fix": False}))
    buildqueue.refresh(run)  # a turn starts
    buildqueue.refresh(child)  # a child's turn: its umbrella's priority
    assert (run / buildqueue.LEVEL_FILE).read_text() == "high\n"
    assert buildqueue.level(root, "ab42e0a7-0") == buildqueue.level(root, "ab42e0a7-3") == "high"
    files.set_level(run, "low")  # kuhy picks low on the card
    assert json.loads((run / files.PRIORITY).read_text())["priority"] == "low"
    assert buildqueue.level(root, "ab42e0a7-0") == buildqueue.level(root, "ab42e0a7-3") == "low"
    (run / buildqueue.LEVEL_FILE).write_text("urgent\n")
    assert buildqueue.level(root, "ab42e0a7-0") == "medium"  # unknown: medium
    assert buildqueue.level(root, "?") == buildqueue.level(root, "../x") == "medium"


def test_t2683_a_restarted_board_check_keeps_its_wait_start() -> None:
    root = buildlock.root()
    queue = root / buildqueue.QUEUE
    queue.mkdir(parents=True)
    (queue / "000000000001").write_text(f"9 gone c1-0 (make test) since {OLD} board\n")
    claimed = buildqueue._claim(root, "c1-0", "make test")
    assert claimed is not None
    claimed[1].close()
    assert f"since {OLD} board" in (queue / "000000000001").read_text()


def test_t2683_python_and_the_wrapper_age_waiters_alike() -> None:
    lib = (Path(buildqueue.__file__).with_name(buildlock.QUEUE_LIB)).read_text()
    assert re.search(r"^AGED=(\d+)", lib, re.MULTILINE)[1] == str(int(buildqueue.AGED))  # type: ignore[index]
    assert re.search(r"^LEVEL_FILE=(\S+)", lib, re.MULTILINE)[1] == buildqueue.LEVEL_FILE  # type: ignore[index]
    assert buildqueue.AGED == 600
