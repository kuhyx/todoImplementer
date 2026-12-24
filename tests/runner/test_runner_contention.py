"""A build over 60 s is its repo's ticket only when it would take that long with the PC to itself (2026-12-24)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from contract_lib import validate
from todoimpl.errors.sources import state_base
from todoimpl.runner import buildlock, buildqueue, contention, heavybuild, holdceiling

START = 1_800_000_000.0
PID = 4_000_001  # no such process: what the tests do not fake reads nothing


@pytest.mark.parametrize(
    ("cpu", "delay", "expected"),
    [
        (10.0, 0.0, 10.0),  # one thread that always ran
        (3.0, 7.0, 3.0),  # one thread that got 3 of the 10 s
        (0.0, 0.0, 10.0),  # it waited for the network: nobody took a CPU from it
        (20.0, 60.0, 2.5),  # eight threads that got a quarter of their time
        (160.0, 160.0, 10.0),  # 32 threads on 16 CPUs that all ran: its own threads, no other work
        (2.0, 2.0, 8.0),  # 6 s asleep, then half speed: only the wait goes
    ],
)
def test_the_time_a_build_would_take_alone(cpu: float, delay: float, expected: float) -> None:
    assert contention.alone(10.0, cpu, delay, 16.0) == pytest.approx(expected)


class Pc:
    """A build slot whose holder gets `share` of the CPU its `threads` threads ask for."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
        self.now, self.cpu, self.waited, self.blind = START, 0.0, 0.0, False
        self.held: list[buildqueue.Ticket] = []
        monkeypatch.setenv("TODOIMPL_HOME", str(home))
        monkeypatch.setattr(holdceiling, "time", SimpleNamespace(time=lambda: self.now, monotonic=time.monotonic))
        monkeypatch.setattr(holdceiling, "_read", lambda _path: buildlock.WRAPPER)
        monkeypatch.setattr(holdceiling, "_sample", lambda pid: (self.cpu, 0, frozenset({pid, pid + 1}), False))
        monkeypatch.setattr(buildqueue, "listing", lambda _base: self.held)
        monkeypatch.setattr(contention, "threads", self.threads)
        monkeypatch.setattr(contention, "width", lambda _pids: 16.0)
        monkeypatch.setattr(contention, "periods", lambda _pid: (int(self.now * 10), int(self.now * 8)))
        monkeypatch.setattr(os, "getloadavg", lambda: (45.0, 40.0, 40.0))
        self.ceiling = holdceiling.Ceiling(object())

    def threads(self, pids: list[int]) -> contention.Threads:
        return {} if self.blind else {pids[0]: (self.cpu, self.waited)}

    def build(self, seq: int, command: str, wall: float, share: float) -> None:
        """Run a build of one thread that gets `share` of a CPU for `wall` s."""
        self.cpu = self.waited = 0.0
        since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.now))
        self.held = [buildqueue.Ticket(seq, PID + seq, "held", "c1-0", command, since)]
        end = self.now + wall
        while self.now < end:
            self.now += contention.STEP
            self.cpu += contention.STEP * share
            self.waited += contention.STEP * (1 - share)
            self.ceiling.measure()
        self.held = []
        self.ceiling.measure()


@pytest.fixture
def pc(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Pc:
    """Return a PC whose every build ran in kuhyx/demo."""
    monkeypatch.setattr(heavybuild, "repo_in", lambda _cwd: "kuhyx/demo")
    return Pc(monkeypatch, tmp_path)


def errors() -> list[dict[str, object]]:
    path = state_base() / "app-errors" / heavybuild.FILE
    if not path.exists():
        return []
    data = json.loads(path.read_text())
    validate("app-error", data, "report")
    return list(data["errors"])


def lines(tmp_path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in (tmp_path / heavybuild.LOG).read_text().splitlines()]


def test_a_contended_build_counts_in_the_one_pc_overloaded_record(
    pc: Pc, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pc.build(1, "flutter build apk", 100, 0.4)
    monkeypatch.setattr(heavybuild, "repo_in", lambda _cwd: "kuhyx/other")
    pc.build(2, "cargo test", 80, 0.3)
    (record,) = errors()
    assert (record["app"], record["repo"]) == ("todoimplementer", "kuhyx/todoImplementer")
    assert (record["signature"], record["kind"]) == ("pc-overloaded", "pc.overload")
    assert (record["count"], record["open"]) == (2, True)
    assert record["detail"] == (
        "last: kuhyx/other, card c1-0, 80 s (about 24 s without other work, 24 s CPU, 56 s of its threads' "
        "time waiting for a CPU, CPU limit hit in 80% of the time, load 45): cargo test"
    )
    first, second = lines(tmp_path)
    assert (first["repo"], second["repo"]) == ("kuhyx/demo", "kuhyx/other")
    assert (first["verdict"], first["wall_s"], first["alone_s"]) == ("overload", 100, 40)
    assert (first["cpu_s"], first["waited_s"], first["load"], first["throttled"]) == (40, 60, 45, 0.8)


def test_a_really_slow_build_is_filed_against_its_repo_with_its_numbers(pc: Pc, tmp_path: Path) -> None:
    pc.build(1, "flutter build apk", 100, 0.9)
    (record,) = errors()
    assert (record["app"], record["kind"], record["count"]) == ("demo", "perf.heavybuild", 1)
    detail = str(record["detail"])
    assert "about 61 s without other work, 61 s CPU, 7 s of its threads' time waiting for a CPU" in detail
    assert "load 45" in detail
    (line,) = lines(tmp_path)
    assert (line["verdict"], line["alone_s"]) == ("slow", 90)


def test_a_build_nobody_could_measure_is_filed_against_its_repo(pc: Pc, tmp_path: Path) -> None:
    pc.blind = True
    pc.build(1, "flutter build apk", 70, 0.2)
    (record,) = errors()
    assert (record["app"], record["kind"]) == ("demo", "perf.heavybuild")
    assert "60 s not measured" in str(record["detail"])
    (line,) = lines(tmp_path)
    assert (line["verdict"], line["unknown_s"]) == ("slow", 70)


def test_a_stretch_with_a_gap_or_too_few_threads_counts_in_full() -> None:
    meter = contention.Meter(0.0)
    meter.look(contention.GAP + 1, 1.0, {1: (1.0, 15.0)}, 16.0)  # the server had restarted
    assert meter.alone == contention.GAP + 1
    meter.look(contention.GAP + 3, 9.0, {1: (1.1, 16.9)}, 16.0)  # 8 s of CPU, we saw the thread of 0.1 s
    assert (meter.alone, meter.unknown) == (contention.GAP + 3, contention.GAP + 3)


def test_a_build_under_the_limit_leaves_no_trace(pc: Pc, tmp_path: Path) -> None:
    pc.build(1, "flutter build apk", 50, 0.1)
    assert errors() == []
    assert not (tmp_path / heavybuild.LOG).exists()


def test_the_kernel_counts_the_wait_of_two_programs_on_one_cpu() -> None:
    cpu = min(os.sched_getaffinity(0))
    spin = f"import os\nos.sched_setaffinity(0, {{{cpu}}})\nprint(flush=True)\nwhile True: pass"
    both = [subprocess.Popen([sys.executable, "-c", spin], stdout=subprocess.PIPE) for _ in range(2)]
    try:
        for one in both:
            assert one.stdout is not None
            one.stdout.readline()
        if not Path(f"/proc/{both[0].pid}/task/{both[0].pid}/schedstat").exists():
            pytest.skip("this kernel does not count a thread's wait for a CPU")
        pids = [one.pid for one in both]
        before = contention.threads(pids)
        started = time.monotonic()
        time.sleep(1)
        after, wall = contention.threads(pids), time.monotonic() - started
    finally:
        for one in both:
            one.kill()
            one.wait(timeout=10)
    for pid in pids:
        ran, stood = (after[pid][i] - before[pid][i] for i in (0, 1))
        assert ran + stood == pytest.approx(wall, rel=0.2)
    assert sum(after[pid][1] - before[pid][1] for pid in pids) >= 0.7 * wall
