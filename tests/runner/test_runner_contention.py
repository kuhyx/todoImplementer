"""A build over 60 s is its repo's ticket only when it would take that long with the PC to itself (2026-12-24)."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from heavybuild_pc import Pc, errors, lines, pc
from todoimpl.runner import contention, crowd, heavybuild

__all__ = ["pc"]  # the fixture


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


def test_a_build_that_lost_nothing_to_other_work_is_never_an_overload(pc: Pc, tmp_path: Path) -> None:
    pc.build(1, "dart test -r json", 60, 0.995)  # kuhyx/tutor, 2027-01-02: 60.0 of its 60.1 s were its own
    (record,) = errors()
    assert (record["app"], record["kind"], record["count"]) == ("demo", "perf.heavybuild", 1)
    (line,) = lines(tmp_path)
    assert line["verdict"] == "slow"
    assert 59 < line["alone_s"] < 60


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


def test_a_wait_under_the_quota_of_its_own_scope_is_no_other_work() -> None:
    """A coverage run under `capped.sh`'s 2.4 CPUs took 60.3 s; the board blamed the PC (wsg-grabber, 2026-12-27)."""
    scope, shared = Path("/x/capped-1-2.scope"), contention.Meter(0.0)
    own = contention.Meter(0.0, held={scope: 5.0})
    for second in range(2, 62, 2):
        tasks = {1: (0.5 * second, 0.5 * second)}
        own.look(second, 0.5 * second, tasks, 2.4, None, {scope: 5.0 + 0.5 * second})
        shared.look(second, 0.5 * second, tasks, 2.4, None, {})
    assert own.alone == pytest.approx(60.0)  # its own limit: it takes this long on a quiet PC, too
    assert shared.alone == pytest.approx(30.0)
    assert own.waited == shared.waited


@pytest.mark.parametrize(("others", "overload"), [(0.0, False), (2.8, False), (21.0, True)])
def test_a_builds_own_threads_that_queue_for_a_cpu_are_no_full_pc(others: float, overload: bool) -> None:  # noqa: FBT001
    """An APK build of 61.2 s on a PC with 18 free CPUs counted as "the PC was too full" (2026-12-28)."""
    meter = contention.Meter(0.0)
    for second in range(0, 62, 2):
        busy = {cpu: second * (2.86 + others) / 24 for cpu in range(24)}
        meter.look(second or 0.001, 2.86 * second, {1: (2.86 * second, 0.3 * second)}, 24.0, None, None, busy)
    assert (meter.alone < heavybuild.LIMIT - 3) == overload


def test_other_work_costs_a_build_no_more_than_the_cpu_time_it_took() -> None:
    """A build that fills its 3 CPUs leaves only what others use, so all its wait counted as theirs (d2c43923)."""
    meter = contention.Meter(0.0)
    for now in range(0, 66, 2):
        busy = {cpu: float(now) for cpu in range(3)}  # 2.85 of the build and 0.15 of others
        meter.look(now or 0.001, 2.85 * now, {1: (2.85 * now, 2.0 * now)}, 24.0, None, None, busy)
    assert meter.alone == pytest.approx(64 * 0.95, abs=0.1)


def test_only_other_work_on_the_cpus_it_may_use_counts() -> None:
    found = crowd.crowd({0: 5.0, 1: 5.0}, {0: 7.0, 1: 5.5, 2: 9.0}, 2.0, 1.0)
    assert found == pytest.approx((0.5, 0.4))
    assert crowd.crowd({}, {0: 7.0}, 2.0, 1.0) == (1.0, 0.0)  # nobody counted
    pid = os.getpid()
    assert crowd.cores([pid]).keys() == os.sched_getaffinity(pid)


def test_only_the_quota_of_a_scope_is_a_builds_own(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cards, scope = tmp_path / "todoimpl.slice", tmp_path / "todoimpl.slice" / "capped-1-2.scope"
    scope.mkdir(parents=True)
    for group, held in ((cards, 9_000_000), (scope, 2_500_000)):
        (group / "cpu.stat").write_text(f"usage_usec 7\nnr_throttled 3\nthrottled_usec {held}\n")
    monkeypatch.setattr(contention, "_cgroups", lambda _pid: [scope, cards])
    assert contention.held_back([1, 2]) == {scope: 2.5}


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
