"""Each build runs only in the company it has time for, and in less of it when the PC is full (d2c43923)."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import pytest
from test_runner_buildroom import QUEUE_SH, _build, _pin, _ticket, base, env
from todoimpl.runner import buildqueue, buildroom, company, contention, diskshare, heavybuild, holdceiling

__all__ = ["base", "env"]  # the fixtures

APK = "flutter build apk --release"
SINCE = "2026-12-27 20:00:00"


def _pc(root: Path, busy: float, disk: tuple[int, int, int] = (0, 0, 0)) -> None:
    """Write the kernel's counts: CPU s used, and the disk's requests, their ms and its busy ms."""
    ticks = int(busy * company.TICK)
    (root / "stat").write_text(f"cpu  {ticks} 0 0 999999 5 0 0 0 0 0\ncpu0 1 1 1 1\n")
    asked, waited, full = disk
    (root / "disk").mkdir(exist_ok=True)
    (root / "disk" / "stat").write_text(f"{asked} 0 0 {waited} 0 0 0 0 0 {full} 0\n")


@pytest.fixture
def pc(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return the folder of a PC with 12 cores, a disk and nothing to do."""
    root = tmp_path / "pc"
    for n in range(24):
        (root / f"cpu{n}" / "topology").mkdir(parents=True)
        (root / f"cpu{n}" / "topology" / "thread_siblings_list").write_text(f"{n % 12},{n % 12 + 12}\n")
    for name, value in (("PROC", root), ("CPUS", root), ("BLOCK", root)):
        monkeypatch.setattr(company, name, value)
    monkeypatch.setattr(company, "disk_of", lambda _root: "disk")
    monkeypatch.setattr(company, "allowed", frozenset)
    _pc(root, 0)
    return root


def _held(seq: int = 1, command: str = APK) -> buildqueue.Ticket:
    return buildqueue.Ticket(seq, os.getpid(), "held", "card-1", command, SINCE)


@pytest.mark.parametrize(
    ("others", "most"), [(0, 3), (4, 3), (5, 2), (7, 2), (9, 1), (24, 1)]
)  # CPUs that work uses which is no build
def test_the_more_other_work_the_fewer_builds(pc: Path, others: float, most: int) -> None:
    use = company.Use("disk")
    use.look(100, {"a": 50})
    _pc(pc, 10 * (others + 6))
    assert use.look(110, {"a": 110}) == most  # the builds themselves used 6 CPUs


def test_a_game_that_takes_half_the_cores_leaves_room_for_fewer_builds(
    pc: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use = company.Use("disk")
    use.look(100, {})
    monkeypatch.setattr(company, "allowed", lambda: frozenset({*range(6, 12), *range(18, 24)}))
    _pc(pc, 10 * 2)  # the game itself
    assert use.look(110, {}) == 1


def test_a_short_look_changes_nothing_and_an_old_one_is_forgotten(pc: Path) -> None:
    use = company.Use(None)
    use.look(100, {})
    _pc(pc, 24 * 5)
    assert use.look(105, {}) == 3  # 5 s are too few
    assert use.look(110, {}) == 1
    assert use.look(130, {}) == 1  # the only look left is this one
    assert use.look(140, {}) == 3


@pytest.mark.parametrize(
    ("disk", "most"),
    [
        ((1000, 5000, 9500), 1),
        ((100_000, 20_000, 9500), 3),  # busy, and quick: 0.2 ms each
        ((1000, 5000, 4000), 3),  # slow, and mostly idle
    ],
)
def test_a_full_disk_holds_one_build(pc: Path, disk: tuple[int, int, int], most: int) -> None:
    use = company.Use("disk")
    use.look(100, {})
    _pc(pc, 0, disk)
    assert use.look(110, {}) == most


@pytest.mark.parametrize(
    ("degrees", "busy", "most"),
    [(71, 6000, 1), (71, 4000, 3), (68, 6000, 3)],  # busy for 6 of 10 s: full once it is hot, before it gets slow
)
def test_a_hot_disk_that_is_busy_holds_one_build(
    pc: Path, monkeypatch: pytest.MonkeyPatch, degrees: int, busy: int, most: int
) -> None:
    (pc / "hwmon0").mkdir()
    (pc / "hwmon0" / "temp1_input").write_text(f"{degrees * 1000}\n")
    monkeypatch.setattr(diskshare, "BLOCK", pc)
    use = company.Use("disk")
    use.look(100, {})
    _pc(pc, 0, (100_000, 20_000, busy))
    assert use.look(110, {}) == most


def test_a_pc_that_names_no_cores_counts_its_threads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(company, "CPUS", tmp_path)
    monkeypatch.setattr(company, "allowed", frozenset)
    assert company.cores() == os.cpu_count()


@pytest.mark.parametrize(
    ("command", "same"),
    [
        ("/x/bin/flutter build apk --release --build-number=7", "flutter build apk --release --build-number"),
        ("flutter test -j 22 test/a_test.dart lib.dart test/ui", "flutter test -j"),
        ("flutter build apk " + "--release " * 10 + "--target-pl", "flutter build apk" + " --release" * 10),
        ("", ""),
    ],
)
def test_a_build_has_one_name_in_all_its_runs(command: str, same: str) -> None:
    assert company.kind(command) == same


def _said(root: Path) -> list[str]:
    return (root / buildroom.MOST).read_text().split()


def _ran(alone: float, wall: float = 70, unknown: float = 0, cpus: float = 3) -> contention.Meter:
    return contention.Meter(since=100, last=100 + wall, alone=alone, unknown=unknown, cpu=cpus * alone)


@pytest.mark.usefixtures("pc")
def test_a_build_near_the_limit_gets_no_company(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(heavybuild, "repo_in", lambda _cwd: "kuhyx/x")
    monkeypatch.setattr(buildroom, "PROC", tmp_path)  # this test may run in a `capped-` group itself
    board, one = company.Company(tmp_path), _held()
    for ran, most in (
        (None, 2),  # nobody has timed it
        (_ran(40), 3),
        (_ran(50), 2),
        (_ran(58), 1),
        (_ran(20, wall=9), 1),  # it failed
        (_ran(20, unknown=6), 1),  # nobody measured it
        (_ran(20), 1),  # most of its work was done
    ):
        if ran is not None:
            board.ended(one, ran)
        board.look([one], {}, {})
        assert _said(tmp_path)[1:] == ["3", f"000000000001:{os.getpid()}={most}"]
    assert int(_said(tmp_path)[0]) > time.time()
    again = company.Company(tmp_path)  # a restarted server knows it still
    again.look([one, _held(2, "ninja"), _held(3, "cargo build")], {}, {})
    assert [word[-1] for word in _said(tmp_path)[2:]] == ["1", "1", "2"]
    for _ in range(company.RUNS):
        again.ended(one, _ran(30))
    again.look([one], {}, {})
    assert _said(tmp_path)[2].endswith("=3")


@pytest.mark.usefixtures("pc")
def test_beside_a_game_only_known_short_builds_pair_up(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """On the six cores a game leaves, two test runs each took 14 and 20 % longer as a pair (2027-01-02)."""
    monkeypatch.setattr(heavybuild, "repo_in", lambda _cwd: "kuhyx/x")
    monkeypatch.setattr(buildroom, "PROC", tmp_path)
    monkeypatch.setattr(company, "allowed", lambda: frozenset({*range(6, 12), *range(18, 24)}))
    board, one = company.Company(tmp_path), _held()
    for ran, most in ((None, 1), (_ran(40), 2), (_ran(50), 1)):
        if ran is not None:
            board.ended(one, ran)
        board.look([one], {}, {})
        assert _said(tmp_path)[2][-1] == str(most)
    monkeypatch.setattr(company, "allowed", lambda: frozenset(range(24)))  # the game has ended
    board.look([one], {}, {})
    assert _said(tmp_path)[2].endswith("=2")


@pytest.mark.usefixtures("pc")
def test_a_build_that_turns_out_long_gets_no_new_company(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """kartka's first coverage run took 314 s; after 150 s a build of 52 s joined it and took 69 (2027-01-01)."""
    monkeypatch.setattr(heavybuild, "repo_in", lambda _cwd: "kuhyx/x")
    monkeypatch.setattr(buildroom, "PROC", tmp_path)
    board, one, next_one = company.Company(tmp_path), _held(), _held(2, "flutter test --coverage")
    key = (one.seq, one.pid)
    for past, ran, most in ((None, 20, 2), (None, 50, 2), (None, 54, 1), (None, 150, 1), (28, 20, 3), (28, 46, 2), (28, 54, 1)):
        if past is not None:
            board.ended(one, _ran(past))
        board.look([one, next_one], {key: 1.0}, {key: _ran(ran)})
        assert [int(word[-1]) for word in _said(tmp_path)[2:]] == [most, 2]
        # The queue lets the next one in only when the lowest of these allows two.
        assert buildroom.most(tmp_path, [one, next_one]) == min(most, 2)
    # One that only waits slows nobody down: an app driven by a program took 0.3 CPUs for 6 min, with 16 builds queued.
    for past, cpus, most in ((28, 0.3, 2), (351, 0.3, 2), (351, 1.0, 1)):
        board.ended(one, _ran(past))
        board.look([one, next_one], {key: 1.0}, {key: _ran(351, cpus=cpus)})
        assert int(_said(tmp_path)[2][-1]) == most


def test_a_build_outside_a_repo_is_known_by_its_folder(
    pc: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test runs of design-gallery's copies of the apps got company each time: 172 s beside 59 s (2027-01-02)."""
    monkeypatch.setattr(heavybuild, "repo_in", lambda _cwd: None)
    board, me = company.Company(tmp_path), pc / str(os.getpid())
    board.look([_held()], {}, {})
    board.ended(_held(), _ran(58))
    assert not (tmp_path / company.TIMES).exists()  # it was gone before we saw its folder
    me.mkdir()
    (me / "cwd").symlink_to("/apps/diet")
    board = company.Company(tmp_path)
    board.look([_held()], {}, {})
    board.ended(_held(), _ran(58))
    assert list(json.loads((tmp_path / company.TIMES).read_text())) == [f"/apps/diet {company.kind(APK)}"]


def test_a_restarted_board_goes_by_what_the_old_one_said(pc: Path, tmp_path: Path) -> None:
    for text, most in (("1798882350 1 1:2=1\n", "1"), ("1798882350 9\n", "3"), ("", "3")):
        (tmp_path / buildroom.MOST).write_text(text)
        company.Company(tmp_path).look([], {}, {})
        until, said = _said(tmp_path)
        assert said == most
        assert int(until) > time.time() + 30  # a restart took more than 12 s, and the queue let all in


@pytest.mark.usefixtures("pc")
def test_only_the_newest_builds_are_kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(company, "BUILDS", 2)
    monkeypatch.setattr(company, "build_of", lambda ticket: ticket.command)
    board = company.Company(tmp_path)
    for command in ("a", "b", "a", "c"):
        board.look([_held(command=command)], {}, {})
        board.ended(_held(command=command), _ran(30))
        board.look([], {}, {})
    assert json.loads((tmp_path / company.TIMES).read_text()) == {"a": [30, 30], "c": [30]}


def test_the_ceiling_tells_what_the_builds_use_and_when_one_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    told: list[object] = []

    class Record:
        def look(self, live: list[buildqueue.Ticket], builds: dict[tuple[int, int], float], ran: dict[tuple[int, int], contention.Meter]) -> None:
            assert {key: meter.alone for key, meter in ran.items()} == dict.fromkeys(builds, pytest.approx(0, abs=5))
            told.append((live, sorted(builds)))

        def ended(self, ticket: buildqueue.Ticket, _meter: contention.Meter) -> None:
            told.append(ticket)

    held = buildqueue.Ticket(4, os.getppid(), "held", "card-1", APK, time.strftime("%Y-%m-%d %H:%M:%S"))
    wait = buildqueue.Ticket(5, os.getppid(), "wait", "card-2", APK, SINCE)
    queue = [held, wait]
    monkeypatch.setattr(buildqueue, "listing", lambda _base: list(queue))
    monkeypatch.setattr(holdceiling, "_read", lambda _path: holdceiling.buildlock.WRAPPER)
    monkeypatch.setattr(holdceiling, "_sample", lambda pid: (1.0, 0, frozenset({pid}), False))
    ceiling = holdceiling.Ceiling(object(), company=Record())  # type: ignore[arg-type]
    ceiling.measure()
    queue.clear()
    ceiling.measure()
    assert told == [([held, wait], [(4, os.getppid())]), held, ([], [])]


def _say(base: Path, pc: int, *each: str, left: float = 60) -> None:
    (base / buildroom.MOST).write_text(" ".join([f"{time.time() + left:.0f}", str(pc), *each]) + "\n")


@pytest.mark.parametrize(
    ("pc_holds", "said", "waits"),
    [
        (3, (3, 3), False),
        (3, (2, 3), False),
        (3, (1, 3), True),
        (3, (3, 1), True),
        (1, (3, 3), True),
        (3, (None, 3), True),  # the board has not seen it yet
    ],
)
def test_a_build_starts_only_where_every_build_has_time_for_it(
    base: Path, env: dict[str, str], pc_holds: int, said: tuple[int | None, int], waits: bool
) -> None:
    _pin(90000)
    with _ticket(base, 1, "held", APK) as ahead, _ticket(base, 2, "wait", APK) as own:
        live = [buildqueue._parse(Path(f.name)) for f in (ahead, own)]
        names = [buildroom.said_as(found) for found in live]
        _say(base, pc_holds, *(f"{t}={n}" for t, n in zip(names, said, strict=True) if n is not None))
        assert buildqueue._short(Path(own.name), [Path(ahead.name)]) is waits
        assert not buildqueue._short(Path(own.name), [])  # the only build always goes
        now = int(time.time())
        call = (
            f'HERE="{base}" SLOTS=3 now={now}; source "{QUEUE_SH}"; read_most; '
            f'with_most "{names[0]}"; with_most "{names[1]}"; echo "$MOST"'
        )
        shell = subprocess.run(["bash", "-uc", call], capture_output=True, text=True, check=True).stdout
        assert (int(shell) <= 1) is waits
        _say(base, 1, left=-5)  # the server stopped: the slots and the memory alone count
        assert not buildqueue._short(Path(own.name), [Path(ahead.name)])
    with _ticket(base, 1, "held", APK):
        _say(base, 1)
        build = _build(env, "flutter", "build", "apk")
        why = "a slot is free but the PC is full or a build has no time to share it: 1 at once now"
        assert build.stderr is not None
        assert any(why in line for line in build.stderr)  # it reads on until the wrapper says so, or ends
        assert build.poll() is None
    build.communicate(timeout=15)
    assert build.returncode == 0
