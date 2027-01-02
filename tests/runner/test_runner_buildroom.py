"""A free build slot is not enough: a build beside another one waits until memory holds it (2026-12-24).

One `flutter test` takes up to 8.6 GB, so three slots took more than the board's 18 GB and the kernel killed
the cards' processes 2,788 times. The wrapper (`wait_turn`) and the board's own checks (`_short`) both look.
"""

from __future__ import annotations

import fcntl
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any

import pytest
from runnerfakes import executable
from todoimpl.runner import buildlock, buildqueue, buildroom, flutter_parts

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

LONG_AGO = "2026-01-01 10:00:00"
GONE = 2**22 + 1  # above the kernel's highest pid: a build whose processes hold nothing
QUEUE_SH = Path(buildqueue.__file__).with_name("buildlock_queue.sh")


def _pin(room: int) -> None:
    Path(os.environ[flutter_parts.ROOM_VAR]).write_text(f"{room}\n")


def _until(check: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + 15
    while not check():
        assert time.monotonic() < deadline, f"{what} never happened"
        time.sleep(0.02)


@pytest.fixture
def base(monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv(buildlock.SLOTS_VAR, "3")
    monkeypatch.setattr(buildqueue, "RECHECK", 0.1)
    root = buildlock.root()
    (root / buildqueue.QUEUE).mkdir(parents=True, exist_ok=True)
    return root


def _ticket(base: Path, seq: int, state: str, command: str, since: str = "", pid: int = GONE) -> IO[Any]:  # noqa: PLR0913, PLR0917 - a ticket's fields
    """Write another build's live ticket: the lock on the returned file keeps it alive."""
    path = base / buildqueue.QUEUE / f"{seq:012d}"
    path.write_text(f"{pid} {state} card-{seq} ({command}) since {since or time.strftime(buildqueue.SINCE)}\n")
    fh = path.open("a")
    fcntl.flock(fh, fcntl.LOCK_EX)
    return fh


@pytest.fixture
def env(base: Path, tmp_path: Path) -> dict[str, str]:
    """Return the environment of a card whose `cmake` and `flutter` go through the wrapper."""
    if "/gatecap.slice/" in Path("/proc/self/cgroup").read_text():
        pytest.skip("a capped git hook skips the queue")  # CI and a plain run do these
    shims = buildlock.ensure(base)
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    for tool in ("cmake", "flutter"):
        executable(fakebin / tool, "#!/bin/bash\nexit 0\n")
    path = f"{shims}:{fakebin}:{os.environ['PATH']}"
    return {**os.environ, "PATH": path, buildlock.CARD_VAR: "card-b"}


def _build(env: dict[str, str], *argv: str) -> subprocess.Popen[str]:
    return subprocess.Popen(argv, env=env, stderr=subprocess.PIPE, text=True)


def test_a_card_build_waits_for_memory_beside_another_build_then_goes(base: Path, env: dict[str, str]) -> None:
    _pin(4000)
    with _ticket(base, 1, "held", "cmake"):  # just started: it may still take 3000 MB
        build = _build(env, "cmake", "B")
        time.sleep(0.6)
        assert build.poll() is None
        _pin(6000)  # another program ended; the build beside it still runs
        said = build.communicate(timeout=15)[1]
    assert build.returncode == 0
    assert "a slot is free but memory is short: 4000 MB left, 6000 MB needed" in said


@pytest.fixture
def in_parts(tmp_path: Path, request: pytest.FixtureRequest) -> Iterator[int]:
    """Return the pid of a test in three parts whose processes hold 300 MB; `dart`: the Dart program runs it."""
    part = "x = bytearray(100 << 20); print(flush=True); input()"
    code = f"""import subprocess
for run in [subprocess.Popen([{sys.executable!r}, "-c", {part!r}], stdin=0) for _ in range(3)]:
    run.wait()
"""
    dart = getattr(request, "param", "") == "dart"
    (tmp_path / ("parts" if dart else "flutter_parts.py")).write_text(code)
    argv = [str(tmp_path / "flutter_run"), "parts"] if dart else [sys.executable, "-IS", f"{tmp_path}/flutter_parts.py"]
    pipes = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE}
    with subprocess.Popen(argv, executable=sys.executable, cwd=tmp_path, text=True, **pipes) as build:
        assert build.stdout is not None
        for _ in range(3):
            build.stdout.readline()
        yield build.pid
        build.kill()  # its parts end with their stdin


@pytest.mark.parametrize("in_parts", ["python", "dart"], indirect=True)
def test_a_test_in_parts_counts_with_its_most_for_as_long_as_it_runs(
    base: Path, env: dict[str, str], in_parts: int
) -> None:
    """Four suites started side by side: each let the next one in 25 s after its start, before it had grown."""
    used, runs = buildroom.took(in_parts)
    assert runs == 3
    assert 300 <= used < 500
    ask = ["bash", "-c", f'source "{QUEUE_SH}"; took {in_parts}; echo "$TOOK $RUNS"']
    shell = subprocess.run(ask, capture_output=True, text=True, check=True).stdout.split()
    assert abs(int(shell[0]) - used) < 20
    assert shell[1] == "3"
    with _ticket(base, 1, "held", "flutter test", LONG_AGO, in_parts) as other, _ticket(base, 2, "wait", "make") as own:
        _pin(3000 + 7500 - used - 50)
        assert buildqueue._short(Path(own.name), [Path(other.name)])
        _pin(3000 + 7500 - used + 50)
        assert not buildqueue._short(Path(own.name), [Path(other.name)])
    with _ticket(base, 1, "held", "flutter test", LONG_AGO, in_parts):
        _pin(3000 + 7500 - used - 50)
        build = _build(env, "cmake", "B")
        time.sleep(0.8)
        assert build.poll() is None
        _pin(3000 + 7500 - used + 50)
        assert build.wait(timeout=15) == 0


def test_e9dfd767_parts_that_share_a_compiler_count_as_one_bigger_run(
    base: Path, env: dict[str, str], tmp_path: Path
) -> None:
    script = tmp_path / "flutter_parts.py"
    script.write_text("import subprocess\nsubprocess.run(['sleep', '60'])\n")
    most = flutter_parts.COMPILER_MB + flutter_parts.MAX_PARTS * flutter_parts.TESTER_MB
    with subprocess.Popen([sys.executable, "-IS", str(script)]) as suite:
        while not buildroom.took(suite.pid)[1]:
            time.sleep(0.05)
        used = buildroom.took(suite.pid)[0]
        with _ticket(base, 1, "held", "flutter test", LONG_AGO, suite.pid) as other:
            with _ticket(base, 2, "wait", "make") as own:
                _pin(3000 + most - used - 50)
                assert buildqueue._short(Path(own.name), [Path(other.name)])
                _pin(3000 + most - used + 50)
                assert not buildqueue._short(Path(own.name), [Path(other.name)])
            _pin(3000 + most - used - 50)
            build = _build(env, "cmake", "B")
            time.sleep(0.8)
            assert build.poll() is None
            _pin(3000 + most - used + 50)
            assert build.wait(timeout=15) == 0
        subprocess.run(["pkill", "-P", str(suite.pid)], check=True)


def test_a_suite_beside_another_build_gets_only_its_share(base: Path, env: dict[str, str], tmp_path: Path) -> None:
    executable(tmp_path / "fakebin/flutter", f'#!/bin/bash\necho "$TODOIMPL_BUILD_SHARE" >{tmp_path}/share\n')
    _pin(9000)
    with _ticket(base, 1, "held", "cmake"):  # it may still take 3000
        assert _build(env, "flutter", "test").wait(timeout=15) == 0
    assert (tmp_path / "share").read_text() == "6000\n"
    assert _build({**env, flutter_parts.SHARE_VAR: "1"}, "flutter", "test").wait(timeout=15) == 0
    assert (tmp_path / "share").read_text() == "\n"  # alone: all there is


def test_the_only_build_goes_with_no_memory_left(base: Path, env: dict[str, str]) -> None:
    _pin(0)
    assert _build(env, "cmake", "A").wait(timeout=15) == 0


def test_a_board_check_waits_for_memory_beside_another_build_then_goes(base: Path) -> None:
    _pin(4000)
    done: list[str] = []

    def check() -> None:
        with buildlock.held("card-b", "cmake test", 0):
            done.append("held")

    with _ticket(base, 1, "held", "cmake"):
        thread = threading.Thread(target=check)
        thread.start()
        time.sleep(0.4)
        assert done == []
        _pin(6000)
        thread.join(10)
        assert done == ["held"]


@pytest.mark.parametrize(
    ("mine", "state", "command", "since", "need"),
    [
        ("make", "held", "make", LONG_AGO, 6000),
        ("make", "held", "flutter test", LONG_AGO, 6000),
        ("flutter test test/a_test.dart", "held", "fvm flutter test test/b_test.dart", "", 6000),
        ("make", "held", "make", "", 6000),
        ("make", "wait", "make", LONG_AGO, 6000),
        ("make", "held", "/opt/flutter/bin/flutter --no-color test", "", 11000),
        ("cd app && flutter test", "held", "flutter build apk", LONG_AGO, 8000),
        ("flutter build apk --dart-define=test", "held", "flutter tester", "", 6000),
    ],
)
def test_what_a_build_needs(base: Path, mine: str, state: str, command: str, since: str, need: int) -> None:  # noqa: PLR0913, PLR0917 - one column each
    with _ticket(base, 1, state, command, since) as other, _ticket(base, 2, "wait", mine) as own:
        ahead = [Path(other.name)]
        _pin(need)
        assert not buildqueue._short(Path(own.name), ahead)
        _pin(need - 1)
        assert buildqueue._short(Path(own.name), ahead)
        assert not buildqueue._short(Path(own.name), [])


def test_a_board_check_counts_as_growing_for_two_minutes(base: Path) -> None:
    """Its ticket names the server, whose processes are not the build's."""
    for age, need in ((60, 6000), (130, 3000)):
        since = time.strftime(buildqueue.SINCE, time.localtime(time.time() - age))
        with _ticket(base, 1, "held", "make", f"{since} board", os.getpid()) as other:
            found = buildqueue._parse(Path(other.name))
            assert buildroom.needs("make") + buildroom.grows(found) == need
            line = Path(other.name).read_text().strip()
            ask = ["bash", "-c", f'source "{QUEUE_SH}"; young=9; held_grows "{line}"']
            shell = subprocess.run(ask, capture_output=True, text=True, check=True).stdout
            assert int(shell) + 3000 == need


def test_room_is_the_least_left_under_any_cap_above(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(flutter_parts.ROOM_VAR)
    monkeypatch.setattr(flutter_parts, "CGROUPS", tmp_path)
    card = tmp_path / "board.slice/card.slice"
    card.mkdir(parents=True)
    for at, cap, used in ((card.parent, str(1000 << 20), 950 << 20), (card, "max", 900 << 20)):
        (at / "memory.max").write_text(f"{cap}\n")
        (at / "memory.current").write_text(f"{used}\n")
        (at / "memory.stat").write_text(f"anon 1\ninactive_file {40 << 20}\nslab_reclaimable {10 << 20}\n")
    assert flutter_parts.room("/board.slice/card.slice") == 100  # 1000 - 950, and 50 of it is only cache
    assert flutter_parts.room("/gone.slice") > 100  # no cap: the PC's available memory


def test_the_wrapper_and_the_board_see_the_same_room(monkeypatch: pytest.MonkeyPatch) -> None:
    """The limits a call shares with others: its own capped.sh cap counts only for the parts (e9e53159)."""
    monkeypatch.delenv(flutter_parts.ROOM_VAR)
    lines = Path("/proc/self/cgroup").read_text().splitlines()
    shared = Path(next((line[3:] for line in lines if line.startswith("0::")), "/"))
    while shared.name.startswith("capped-"):  # `make test` runs under capped.sh
        shared = shared.parent

    def near() -> bool:  # other programs take and give memory between the two looks
        ask = ["bash", "-c", f'source "{QUEUE_SH}"; room; echo "$ROOM"']
        shell = int(subprocess.run(ask, capture_output=True, text=True, check=True).stdout)
        return shell > 0 and abs(shell - flutter_parts.room(str(shared))) < 300

    _until(near, "the same room in both")


def test_a_parked_place_another_process_looks_at_is_no_live_build(base: Path, env: dict[str, str]) -> None:
    _pin(0)  # a live build ahead would make this one wait for memory
    with _ticket(base, 1, "parked", "cmake") as place:  # the flock: a waiter's probe
        old = time.time() - buildqueue.HOLD - 1
        os.utime(place.name, (old, old))
        assert _build(env, "cmake", "B").wait(timeout=15) == 0
        wrapper = base / buildlock.WRAPPER
        said = subprocess.run([wrapper, "--queue"], env=env, capture_output=True, text=True, timeout=20, check=True)
        assert "card-1" not in said.stdout
        assert [t.card for t in buildqueue.listing(base)] == []
        assert Path(place.name).exists()


def test_an_expired_parked_place_is_removed(base: Path, env: dict[str, str]) -> None:
    for seq, argv in ((1, ["cmake", "B"]), (2, [str(base / buildlock.WRAPPER), "--queue"])):
        path = base / buildqueue.QUEUE / f"{seq:012d}"
        path.write_text(f"1 parked card-1 (cmake) since {LONG_AGO}\n")
        os.utime(path, (0, 0))
        assert _build(env, *argv).wait(timeout=15) == 0
        assert not path.exists()


def test_a_young_small_job_counts_less_what_it_already_holds(base: Path, env: dict[str, str], in_parts: int) -> None:
    """Counted flat, four young small jobs held 6 GB back that the free memory already lacked."""
    used = buildroom.took(in_parts)[0]
    small = base / "small.queue"
    small.mkdir(parents=True, exist_ok=True)
    path = small / f"{1:012d}"
    path.write_text(f"{in_parts} held card-s (pnpm run lint) since {time.strftime(buildqueue.SINCE)}\n")
    with _ticket(base, 1, "held", "make"):  # it may still take 3000, the build asks 3000
        _pin(6000 + 1500 - used - 50)
        build = _build(env, "cmake", "B")
        time.sleep(0.8)
        assert build.poll() is None
        _pin(6000 + 1500 - used + 50)
        assert build.wait(timeout=15) == 0
