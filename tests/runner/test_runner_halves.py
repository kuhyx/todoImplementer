"""Builds that run at once each keep to a half of the processor with its own cache (d2c43923)."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from heavybuild_pc import PID, Pc, pc
from todoimpl.runner import buildqueue, halves, holdceiling

__all__ = ["pc"]  # the fixture


def _piece(size: float, half: int | None = None, least: float = 0.0) -> halves.Piece:
    return halves.Piece(frozenset(), 0.0, 0.0, least, size, half)


def _placed(*pieces: halves.Piece) -> list[int | None]:
    halves.place(list(pieces), 2)
    return [p.half for p in pieces]


def test_the_list_of_cpus_a_kernel_file_names() -> None:
    assert halves.cpu_list("0-2,12,14-15\n") == {0, 1, 2, 12, 14, 15}
    assert halves.cpu_list("") == frozenset()


def test_the_halves_are_the_cpus_that_share_a_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for cpu, shared in enumerate(("0-1,4", "0-1,4", "2-3", "2-3", "0-1,4")):
        folder = tmp_path / f"cpu{cpu}" / "cache" / "index3"
        folder.mkdir(parents=True)
        (folder / "shared_cpu_list").write_text(f"{shared}\n")
    monkeypatch.setattr(halves, "CPUS", tmp_path)
    assert halves.groups() == [{0, 1, 4}, {2, 3}]


def test_one_piece_of_work_may_use_the_whole_processor() -> None:
    assert _placed(_piece(7.0, half=1)) == [None]


def test_two_builds_get_one_half_each_and_a_third_joins_the_emptier_one() -> None:
    assert sorted(_placed(_piece(3.0), _piece(3.0)), key=str) == [0, 1]
    assert _placed(_piece(5.0, 0), _piece(3.0, 1), _piece(3.0)) == [0, 1, 1]


def test_two_builds_share_a_half_next_to_an_emulator_that_draws() -> None:
    assert _placed(_piece(10.0), _piece(3.0), _piece(3.0)) == [0, 1, 1]


def test_a_piece_moves_only_when_that_evens_the_halves_out() -> None:
    assert _placed(_piece(3.0, 0), _piece(3.0, 1), _piece(10.0, 1)) == [0, 0, 1]  # the emulator began to draw
    one, two, _ = _placed(_piece(3.0, 0), _piece(3.0, 0), _piece(0.0, 1))
    assert {one, two} == {0, 1}  # it stopped: the builds get one half each again
    assert _placed(_piece(3.0, 0), _piece(2.0, 0), _piece(3.0, 1)) == [0, 0, 1]  # it would help by 2 CPUs only


def test_one_build_keeps_to_a_half_while_other_work_runs_behind_it() -> None:
    piece = _piece(3.0)
    halves.place([piece], 2, company=True)
    assert piece.half == 0


def test_the_work_behind_the_builds_gets_the_half_with_the_least_of_theirs() -> None:
    assert halves.aside([_piece(3.0, 0)], 2, None) == 1
    assert halves.aside([_piece(3.0, 1)], 2, 1) == 0  # a build came to its half
    assert halves.aside([_piece(5.0, 0), _piece(3.0, 1)], 2, 0) == 0  # 2 CPUs are not worth empty caches


def test_a_build_counts_for_three_cpus_before_it_has_shown_its_use() -> None:
    piece = halves.Piece(frozenset(), 0.0, 0.0, halves.NEED)
    assert piece.size == halves.NEED
    for second in range(2, 42, 2):
        piece.look(frozenset(), 7.0 * second, float(second))
    assert piece.size == pytest.approx(7.0, abs=0.1)


@pytest.fixture
def split(monkeypatch: pytest.MonkeyPatch) -> Iterator[halves.Halves]:
    """Yield the placement for a PC whose CPUs form two halves, with no emulator (a real one is never touched).

    One CPU is left out: the PC's own board moves every build that has all CPUs or a real half, so this test's
    processes too, in the middle of a test.
    """
    before = os.sched_getaffinity(0)
    cpus = sorted(before)[1:]
    if len(cpus) < 2:
        pytest.skip("one CPU has no halves")
    os.sched_setaffinity(0, cpus)
    half = len(cpus) // 2
    monkeypatch.setattr(halves, "groups", lambda: [frozenset(cpus[:half]), frozenset(cpus[half:])])
    monkeypatch.setattr(halves, "emulators", list)
    monkeypatch.setattr(halves, "background", frozenset)
    monkeypatch.setattr(halves, "allowed", frozenset)
    yield halves.Halves()
    os.sched_setaffinity(0, before)


SPIN = """import os, sys, threading, time
if len(sys.argv) > 1:
    os.sched_setaffinity(0, {int(sys.argv[1])})
threading.Thread(target=time.sleep, args=(60,), daemon=True).start()
print(flush=True)
time.sleep(60)
"""


@pytest.fixture
def procs() -> Iterator[list[subprocess.Popen[bytes]]]:
    found: list[subprocess.Popen[bytes]] = []
    yield found
    for one in found:
        one.kill()
        one.wait(timeout=10)


def _start(procs: list[subprocess.Popen[bytes]], *args: str) -> frozenset[int]:
    one = subprocess.Popen([sys.executable, "-c", SPIN, *args], stdout=subprocess.PIPE)
    procs.append(one)
    assert one.stdout is not None
    one.stdout.readline()
    return frozenset({one.pid})


def _cpus(pids: frozenset[int]) -> set[frozenset[int]]:
    """Return the CPUs of every thread of the processes."""
    tasks = [task for pid in pids for task in Path(f"/proc/{pid}/task").iterdir()]
    assert len(tasks) == 2 * len(pids)
    return {frozenset(os.sched_getaffinity(int(task.name))) for task in tasks}


def test_every_thread_of_two_builds_keeps_to_its_half_until_one_ends(
    split: halves.Halves, procs: list[subprocess.Popen[bytes]]
) -> None:
    one, two = _start(procs), _start(procs)
    split.look({"one": (one, 0.0)}, 0.0)
    assert _cpus(one) == {split.all}
    split.look({"one": (one, 1.0), "two": (two, 0.0)}, 2.0)
    assert [_cpus(one), _cpus(two)] == [{split.groups[0]}, {split.groups[1]}]
    split.look({"two": (two, 1.0)}, 4.0)  # what a build leaves running is free again, too
    assert [_cpus(one), _cpus(two)] == [{split.all}, {split.all}]


def test_a_build_that_chose_its_own_cpus_keeps_them(
    split: halves.Halves, procs: list[subprocess.Popen[bytes]]
) -> None:
    if len(split.groups[1]) < 2:
        pytest.skip("a half of one CPU looks like the build's own choice")
    cpu = max(split.all)
    one, two = _start(procs, str(cpu)), _start(procs)
    split.look({"one": (one, 0.0), "two": (two, 0.0)}, 0.0)
    assert _cpus(one) == {frozenset({cpu})}
    assert _cpus(two) == {split.groups[1]}


def test_a_build_next_to_an_emulator_of_the_board_gets_the_other_half(
    split: halves.Halves, procs: list[subprocess.Popen[bytes]], monkeypatch: pytest.MonkeyPatch
) -> None:
    build, emulator = _start(procs), _start(procs)
    monkeypatch.setattr(halves, "emulators", lambda: sorted(emulator))
    split.look({"build": (build, 0.0)}, 0.0)
    assert [_cpus(build), _cpus(emulator)] == [{split.groups[0]}, {split.groups[1]}]
    split.look({}, 2.0)
    assert _cpus(emulator) == {split.all}


def test_a_compile_that_runs_behind_everything_leaves_a_half_to_the_build(
    split: halves.Halves, procs: list[subprocess.Popen[bytes]], monkeypatch: pytest.MonkeyPatch
) -> None:
    build, behind = _start(procs), _start(procs)
    monkeypatch.setattr(halves, "background", lambda: behind)
    split.look({}, 0.0)
    assert _cpus(behind) == {split.all}
    split.look({"build": (build, 0.0)}, 2.0)
    assert [_cpus(build), _cpus(behind)] == [{split.groups[0]}, {split.groups[1]}]
    split.look({}, 4.0)
    assert [_cpus(build), _cpus(behind)] == [{split.all}, {split.all}]


def test_a_compile_behind_a_build_keeps_to_the_last_cores_while_a_game_has_the_other_half(
    split: halves.Halves, procs: list[subprocess.Popen[bytes]], monkeypatch: pytest.MonkeyPatch
) -> None:
    if len(split.groups[1]) < 4:
        pytest.skip("too few CPUs")
    build, behind = _start(procs), _start(procs)
    monkeypatch.setattr(halves, "background", lambda: behind)
    monkeypatch.setattr(halves, "allowed", lambda: split.groups[1])
    split.look({"build": (build, 0.0)}, 0.0)
    assert _cpus(build) == {split.all}
    assert _cpus(behind) == {halves.last_cores(split.groups[1])}
    split.look({}, 2.0)
    assert _cpus(behind) == {split.all}
    split.look({"build": (build, 0.0)}, 4.0)
    monkeypatch.setattr(halves, "allowed", frozenset)  # the game ends before the build
    split.look({"build": (build, 0.0)}, 6.0)
    assert [_cpus(build), _cpus(behind)] == [{split.groups[0]}, {split.groups[1]}]


def test_the_last_cores_are_a_third_with_both_threads_of_each(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for cpu in range(24):
        folder = tmp_path / f"cpu{cpu}" / "topology"
        folder.mkdir(parents=True)
        (folder / "thread_siblings_list").write_text(f"{cpu % 12},{cpu % 12 + 12}\n")
    monkeypatch.setattr(halves, "CPUS", tmp_path)
    assert halves.last_cores(halves.cpu_list("6-11,18-23")) == {10, 11, 22, 23}
    assert halves.last_cores(frozenset({3})) == {3}


def test_the_cpus_a_game_leaves_are_read_from_the_nearest_group_that_has_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(halves, "MANAGER", tmp_path / "user-1000.slice" / "user@1000.service")
    assert halves.allowed() == frozenset()
    (tmp_path / "cpuset.cpus.effective").write_text("6-7,18\n")
    assert halves.allowed() == {6, 7, 18}


def test_a_new_server_frees_the_compile_the_old_one_kept_to_a_half(
    split: halves.Halves, procs: list[subprocess.Popen[bytes]], monkeypatch: pytest.MonkeyPatch
) -> None:
    build, behind = _start(procs), _start(procs)
    monkeypatch.setattr(halves, "background", lambda: behind)
    split.look({"build": (build, 0.0)}, 0.0)
    halves.Halves().look({}, 0.0)
    assert _cpus(behind) == {split.all}


def test_only_the_slices_of_the_idle_class_run_behind_the_builds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, idle, pid in (("pygbuild.slice", 1, 11), ("app.slice", 0, 12)):
        scope = tmp_path / name / "run-1.scope"
        scope.mkdir(parents=True)
        (tmp_path / name / "cpu.idle").write_text(f"{idle}\n")
        (tmp_path / name / "cgroup.procs").write_text("")
        (scope / "cgroup.procs").write_text(f"{pid}\n{pid + 10}\n")
    monkeypatch.setattr(halves, "MANAGER", tmp_path)
    assert halves.background() == {11, 21}


def test_only_the_emulators_of_the_boards_slice_count(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for pid, name, group in (
        (11, "qemu-system-x86", "/user.slice/todoimpl.slice/todoimpl-side.slice/emulator-run-5554.service"),
        (12, "qemu-system-x86", "/user.slice/app.slice/android-studio.scope"),
        (13, "java", "/user.slice/todoimpl.slice/x.scope"),
    ):
        (tmp_path / str(pid)).mkdir()
        (tmp_path / str(pid) / "comm").write_text(f"{name}\n")
        (tmp_path / str(pid) / "cgroup").write_text(f"0::{group}\n")
    monkeypatch.setattr(halves, "PROC", tmp_path)
    assert halves.emulators() == [11]


def test_a_pc_with_one_cache_is_left_alone(
    procs: list[subprocess.Popen[bytes]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(halves, "groups", lambda: [frozenset(os.sched_getaffinity(0))])
    one, two = _start(procs), _start(procs)
    before = _cpus(one)
    halves.Halves().look({"one": (one, 0.0), "two": (two, 0.0)}, 0.0)
    assert _cpus(one) | _cpus(two) == before


def test_the_watch_of_the_held_builds_hands_each_one_over(pc: Pc, monkeypatch: pytest.MonkeyPatch) -> None:
    looks: list[dict[object, object]] = []

    class Record:
        def look(self, builds: dict[object, object]) -> None:
            looks.append(builds)

    ceiling = holdceiling.Ceiling(object(), halves=Record())  # type: ignore[arg-type]
    since = "2027-01-15 09:00:00"
    pc.held = [buildqueue.Ticket(n, PID + n, "held", "c1-0", "flutter build apk", since) for n in (1, 2)]
    ceiling.measure()
    pc.held = []
    ceiling.measure()
    pc.held = [buildqueue.Ticket(3, PID + 1, "held", "c1-0", "cmake --build b", since)]  # it keeps every CPU
    ceiling.measure()
    assert looks == [{(n, PID + n): (frozenset({PID + n, PID + n + 1}), 0.0) for n in (1, 2)}, {}, {}]
