"""A card build waits at most its cap per call for the build lock; the repeat keeps its place."""

from __future__ import annotations

import fcntl
import os
import subprocess
import time
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from todoimpl.runner import buildlock, buildqueue

if TYPE_CHECKING:
    from collections.abc import Callable

# gate_cap.sh's slice: the wrapper never waits there (in_gate), so nothing can queue; CI runs these
pytestmark = pytest.mark.skipif(
    "/gatecap.slice/" in Path("/proc/self/cgroup").read_text(), reason="a capped git hook skips the queue"
)
CAP = "2"  # s: the turn's cap is 40; the script reads the env, so the test shrinks it
GATED = (
    '#!/bin/bash\necho "start $1" >> "$BUILD_LOG"\n'
    'while [[ -n "${GO_FILE:-}" && ! -e "$GO_FILE" ]]; do sleep 0.02; done\n'
)


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    monkeypatch.setenv("TODOIMPL_BUILD_SLOTS", "3")
    shims = buildlock.ensure(buildlock.root())
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    (fakebin / "cargo").write_text(GATED)
    (fakebin / "cargo").chmod(0o755)
    return {
        **os.environ,
        "PATH": f"{shims}:{fakebin}:{os.environ['PATH']}",
        "BUILD_LOG": str(tmp_path / "log"),
        buildlock.CAP_VAR: CAP,
        buildlock.CARD_VAR: "card-x",
    }


def _until(check: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + 15
    while not check():
        assert time.monotonic() < deadline, f"{what} never happened"
        time.sleep(0.02)


def _starts(env: dict[str, str]) -> list[str]:
    path = Path(env["BUILD_LOG"])
    return path.read_text().splitlines() if path.exists() else []


def _holders(env: dict[str, str], tmp_path: Path) -> list[subprocess.Popen[bytes]]:
    held = [
        subprocess.Popen(["cargo", f"H{n}"], env={**env, "GO_FILE": str(tmp_path / f"go{n}")})
        for n in range(3)
    ]
    _until(lambda: len(_starts(env)) == 3, "three builds holding")
    return held


def _run(env: dict[str, str], arg: str) -> tuple[subprocess.CompletedProcess[str], float]:
    start = time.monotonic()
    done = subprocess.run(["cargo", arg], env=env, capture_output=True, text=True, timeout=30, check=False)
    return done, time.monotonic() - start


def test_the_fourth_build_comes_back_with_its_place_and_who_holds_the_slots(
    env: dict[str, str], tmp_path: Path
) -> None:
    held = _holders(env, tmp_path)
    done, took = _run(env, "W")
    assert done.returncode == 75
    assert int(CAP) <= took < int(CAP) + 3
    assert "queued: position 4 of 4" in done.stderr
    assert "run the same command again within 120 s" in done.stderr
    assert "(cargo H0)" in done.stderr
    for n in range(3):
        (tmp_path / f"go{n}").touch()
    assert [p.wait(timeout=20) for p in held] == [0, 0, 0]


def test_the_repeat_keeps_its_place_ahead_of_a_later_arrival(env: dict[str, str], tmp_path: Path) -> None:
    held = _holders(env, tmp_path)
    first, _ = _run(env, "W")
    assert first.returncode == 75
    (queued,) = buildqueue.tickets(buildlock.root())[3:] or [None]
    assert queued is not None
    number = queued.name
    gated = {**env, buildlock.CAP_VAR: "0", "GO_FILE": str(tmp_path / "goW")}
    later = subprocess.Popen(["cargo", "L"], env=gated)
    _until(lambda: len(buildqueue.tickets(buildlock.root())) == 5, "the later build queueing")
    again = subprocess.Popen(["cargo", "W"], env=gated)
    _until(lambda: again.pid in {t.pid for t in buildqueue.listing(buildlock.root())}, "the repeat queueing")
    assert [t.seq for t in buildqueue.listing(buildlock.root()) if t.pid == again.pid] == [int(number)]
    (tmp_path / "go0").touch()  # one slot frees: the repeat goes first although L queued before it started
    _until(lambda: len(_starts(env)) == 4, "the repeat starting")
    time.sleep(0.5)
    assert _starts(env)[3:] == ["start W"]  # L is still queued behind it
    for name in ("goW", "go1", "go2"):
        (tmp_path / name).touch()
    assert [p.wait(timeout=20) for p in (*held, again, later)] == [0] * 5


def _away(ticket: Path, seconds: float) -> None:
    """Make a parked place look as if its card left `seconds` ago."""
    then = time.time() - seconds
    os.utime(ticket, (then, then))


def test_a_place_keeps_its_slot_for_a_quick_card_and_lets_others_by_after_that(
    env: dict[str, str], tmp_path: Path
) -> None:
    held = _holders(env, tmp_path)
    assert _run(env, "W")[0].returncode == 75
    (ticket,) = buildqueue.tickets(buildlock.root())[3:]
    gated = {**env, buildlock.CAP_VAR: "0"}
    passer = subprocess.Popen(["cargo", "L"], env={**gated, "GO_FILE": str(tmp_path / "goL")})
    _until(lambda: len(buildqueue.tickets(buildlock.root())) == 5, "the later build queueing")
    _away(ticket, 0)
    (tmp_path / "go0").touch()
    time.sleep(3)  # longer than one look (RECHECK): the free slot waits for W's card
    assert len(_starts(env)) == 3
    _away(ticket, buildqueue.HOLD + 1)
    _until(lambda: _starts(env)[3:] == ["start L"], "the later build passing the absent card")
    (buildlock.root() / "card-high").mkdir()
    (buildlock.root() / "card-high" / buildqueue.LEVEL_FILE).write_text("high\n")
    behind = subprocess.Popen(["cargo", "M"], env={**gated, buildlock.CARD_VAR: "card-high"})
    _until(lambda: len(buildqueue.tickets(buildlock.root())) == 5, "a third build queueing")
    again = subprocess.Popen(["cargo", "W"], env={**gated, "GO_FILE": str(tmp_path / "goW")})
    _until(lambda: again.pid in {t.pid for t in buildqueue.listing(buildlock.root())}, "the late card back")
    time.sleep(0.5)
    assert len(_starts(env)) == 4  # still three builds at once: the late card gets no fourth slot
    (tmp_path / "go1").touch()
    _until(lambda: len(_starts(env)) == 5, "the late card's build")
    time.sleep(0.5)
    assert _starts(env)[4:] == ["start W"]  # it has the next slot, even before a high card that came later
    for name in ("goW", "goL", "go2"):
        (tmp_path / name).touch()
    assert [p.wait(timeout=20) for p in (*held, passer, again, behind)] == [0] * 6


def test_a_card_keeps_its_place_while_a_waiter_looks_at_it(env: dict[str, str], tmp_path: Path) -> None:
    held = _holders(env, tmp_path)
    assert _run(env, "W")[0].returncode == 75
    (ticket,) = buildqueue.tickets(buildlock.root())[3:]
    with ticket.open("rb") as look:
        fcntl.flock(look, fcntl.LOCK_EX)
        again = subprocess.Popen(["cargo", "W"], env={**env, buildlock.CAP_VAR: "0"})
        time.sleep(0.5)
    _until(lambda: again.pid in {t.pid for t in buildqueue.listing(buildlock.root())}, "the card back")
    assert [t.seq for t in buildqueue.listing(buildlock.root()) if t.pid == again.pid] == [4]
    for n in range(3):
        (tmp_path / f"go{n}").touch()
    assert [p.wait(timeout=20) for p in (*held, again)] == [0] * 4


def test_a_parked_place_that_nobody_claims_runs_out(env: dict[str, str], tmp_path: Path) -> None:
    held = _holders(env, tmp_path)
    done, _ = _run(env, "W")
    assert done.returncode == 75
    (ticket,) = buildqueue.tickets(buildlock.root())[3:]
    old = time.time() - buildqueue.PARK - 1
    os.utime(ticket, (old, old))
    assert [t.seq for t in buildqueue.listing(buildlock.root())] == [1, 2, 3]  # the server's look removes it
    assert not ticket.exists()
    for n in range(3):
        (tmp_path / f"go{n}").touch()
    assert [p.wait(timeout=20) for p in held] == [0, 0, 0]


def test_without_a_cap_a_build_waits_as_long_as_it_takes(env: dict[str, str], tmp_path: Path) -> None:
    held = _holders(env, tmp_path)
    env = {**env, buildlock.CAP_VAR: "0"}
    waiter = subprocess.Popen(["cargo", "W"], env=env)
    time.sleep(3)
    assert waiter.poll() is None
    for n in range(3):
        (tmp_path / f"go{n}").touch()
    assert [p.wait(timeout=20) for p in (*held, waiter)] == [0, 0, 0, 0]


def test_a_card_turn_gets_the_cap_in_its_env() -> None:
    assert buildlock.turn_env("card1")[buildlock.CAP_VAR] == "40"
