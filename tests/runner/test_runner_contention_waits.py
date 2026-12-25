"""Time a build stood still for a disk or memory other work took is not its own; what it causes itself is."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from heavybuild_pc import Pc, errors, lines, pc
from todoimpl.runner import contention

__all__ = ["pc"]  # the fixture

GROUP = Path("/sys/fs/cgroup/shared.slice/card.scope")


def test_a_build_that_waited_for_a_disk_other_work_kept_busy_is_an_overload(pc: Pc, tmp_path: Path) -> None:
    """24 Dec, 11:39: a lint of 5 s took 102 s with 13 s of CPU; other work read 215 MB per second.

    The lint reads up to 294 MB when none of its files is in memory, so its own reads explain 6 s of the wait.
    """
    pc.waits = contention.Waits(GROUP, 0.0, 0, 0.0, 7e9, 9e12)
    pc.build(1, "pnpm lint", 100, 0.1, disk=0.8, moved=2.94e6, others=215e6)
    (record,) = errors()
    assert (record["app"], record["kind"]) == ("todoimplementer", "pc.overload")
    assert "73 s waiting for a disk that other work kept busy" in str(record["detail"])
    (line,) = lines(tmp_path)
    assert (line["verdict"], line["alone_s"], line["disk_s"], line["stalled_s"]) == ("overload", 17.4, 72.6, 0)


@pytest.mark.parametrize(
    ("moved", "others"),
    [
        (50e6, 215e6),  # it reads and writes a lot: a quiet disk needs that long, too
        (0.1e6, 20e6),  # it waits for each small write to reach the disk, and other work is quiet
    ],
)
def test_a_build_slow_by_its_own_use_of_the_disk_is_its_repos_ticket(
    pc: Pc, tmp_path: Path, moved: float, others: float
) -> None:
    pc.waits = contention.Waits(GROUP, 0.0, 0, 0.0, 0, 0)
    pc.build(1, "pnpm lint", 100, 0.1, disk=0.9, moved=moved, others=others)
    (record,) = errors()
    assert (record["app"], record["kind"]) == ("demo", "perf.heavybuild")
    (line,) = lines(tmp_path)
    assert (line["verdict"], line["alone_s"], line["disk_s"]) == ("slow", 100, 0)


def test_a_build_that_stood_still_for_memory_other_work_took_is_an_overload(pc: Pc, tmp_path: Path) -> None:
    """A wait for a page that was pushed out counts as memory and as disk: it goes only once."""
    pc.waits = contention.Waits(GROUP, 500.0, 3, 0.0, 0, 0)
    pc.build(1, "pnpm lint", 100, 0.1, memory=0.8, disk=0.8, moved=5e6, others=215e6)
    (record,) = errors()
    assert (record["app"], record["kind"]) == ("todoimplementer", "pc.overload")
    assert "78 s without memory" in str(record["detail"])  # the first look only learns where the counter stands
    (line,) = lines(tmp_path)
    assert (line["verdict"], line["alone_s"], line["stalled_s"], line["disk_s"]) == ("overload", 11.6, 78.4, 0)


def test_a_build_that_fills_its_own_memory_limit_is_its_repos_ticket(pc: Pc, tmp_path: Path) -> None:
    pc.waits = contention.Waits(GROUP, 0.0, 0, 0.0, 0, 0)
    pc.build(1, "pnpm lint", 100, 0.1, memory=0.9, hits=3)
    (record,) = errors()
    assert (record["app"], record["kind"]) == ("demo", "perf.heavybuild")
    (line,) = lines(tmp_path)
    assert (line["verdict"], line["alone_s"], line["stalled_s"]) == ("slow", 100, 0)


def test_a_build_that_moves_to_another_cgroup_starts_its_counts_afresh() -> None:
    meter = contention.Meter(0.0)
    own, busy = GROUP / "own", 300e6  # bytes other work moves in 2 s
    for now, waits in (
        (2.0, contention.Waits(GROUP, 10.0, 0, 1.0, 0, 0)),
        (4.0, contention.Waits(own, 90.0, 0, 1.0, 0, busy)),
        (6.0, None),  # not measured
        (8.0, contention.Waits(own, 99.0, 0, 1.0, 0, 3 * busy)),
    ):
        meter.look(now, 0.0, {1: (0.0, 0.0)}, 16.0, waits)
        assert (meter.alone, meter.stalled, meter.disk) == (now, 0.0, 0.0)
    meter.look(10.0, 0.0, {1: (0.0, 0.0)}, 16.0, contention.Waits(own, 100.5, 0, 0.0, 0, 4 * busy))
    assert (meter.alone, meter.stalled, meter.disk) == (8.5, 1.5, 0.0)
    # A process that ended took its bytes with it: nobody knows what the build read, so the wait is its own.
    meter.look(12.0, 0.0, {1: (0.0, 0.0)}, 16.0, contention.Waits(own, 100.5, 0, 1.0, -1, 5 * busy))
    assert (meter.alone, meter.disk) == (10.5, 0.0)


def test_the_time_its_busiest_thread_ran_or_stood_ready_is_no_wait_for_a_disk() -> None:
    """The looks say half of the time, but one thread ran 1.4 of the 2 s: at most 0.6 s are left."""
    meter = contention.Meter(0.0, counters=contention.Waits(GROUP, 0.0, 0, 0.0, 0, 0))
    meter.look(2.0, 1.5, {1: (1.4, 0.0), 2: (0.1, 0.0)}, 16.0, contention.Waits(GROUP, 0.0, 0, 0.5, 0, 300e6))
    assert (meter.alone, meter.disk) == (pytest.approx(1.4), pytest.approx(0.6))


def test_the_counters_are_those_of_the_cgroup_most_of_the_build_is_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    proc, root, block = tmp_path / "proc", tmp_path / "cgroup", tmp_path / "block"
    for name, path in (("PROC", proc), ("CGROUP", root), ("BLOCK", block)):
        monkeypatch.setattr(contention, name, path)
    for pid, group in ((1, "card.scope"), (2, "card.scope/call"), (3, "card.scope/call")):
        state(proc, pid, "S")
        (proc / str(pid) / "cgroup").write_text(f"0::/{group}\n")
        (proc / str(pid) / "io").write_text("rchar: 999\nwchar: 999\nsyscr: 9\nread_bytes: 4096\nwrite_bytes: 100\n")
    for disk, real in (("nvme0n1", True), ("sda", True), ("loop0", False)):  # a loop's data is on the disk, too
        (block / disk / "device" if real else block / disk).mkdir(parents=True)
        (block / disk / "stat").write_text("  9  0  1000  7  5  0  24  8  0  4  4  0  0  0  0  0  0\n")
    call = root / "card.scope/call"
    call.mkdir(parents=True)
    pressure = "some avg10=0.00 avg60=0.00 avg300=0.00 total=9000000\nfull avg10=0.00 avg60=0.00 avg300=0.00 total={}\n"
    (call / "memory.pressure").write_text(pressure.format(2500000))
    assert contention.waits([1, 2, 3]) is None  # one counter is missing
    (call / "memory.events.local").write_text("low 0\nhigh 0\nmax 7\noom 0\noom_kill 0\n")
    assert contention.waits([1, 2, 3]) == contention.Waits(call, 2.5, 7, 0.0, 3 * 4196, 2 * 1024 * 512)
    assert contention.waits([]) is None


def state(proc: Path, pid: int, *threads: str) -> None:
    """Write the state of each thread of a process as the kernel shows it."""
    for tid, letter in enumerate(threads, pid):
        task = proc / str(pid) / "task" / str(tid)
        task.mkdir(parents=True, exist_ok=True)
        (task / "stat").write_text(f"{tid} (tokio (R) 1) {letter} 1 1 0\n")


def test_a_build_stands_still_for_a_disk_when_no_thread_runs_and_one_waits_for_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The kernel's own count (`io.pressure`) shows a tenth of it when the thread wakes on another CPU each time."""
    monkeypatch.setattr(contention, "PROC", tmp_path)
    then = iter([("S", "D"), ("R", "D"), ("S", "S")])  # what the second, third and fourth look see
    monkeypatch.setattr(contention, "time", SimpleNamespace(sleep=lambda _s: state(tmp_path, 10, *next(then))))
    state(tmp_path, 10, "D", "D")
    state(tmp_path, 20, "S")
    assert contention.still([10, 20]) == 0.5
