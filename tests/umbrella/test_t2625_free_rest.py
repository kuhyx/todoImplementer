"""T2625: a free umbrella's resting children wait their turn, and at most FREE_PARALLEL drives work at once.

Live (2026-11-29): the no-limit umbrella re-drove itself every few seconds: it rested `paused_limit` on its
private children, the free route took it straight back, and each drive restarted every resting child (they
paused again at once, a feed line each, and the retrying ones skipped their backoff). A Retry restarted all 40
public children at once, which the free models answered with 503 queue timeouts.
"""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from todoimpl.board import state as store
from todoimpl.board.state import RunState
from todoimpl.credits import route
from todoimpl.runner import chain, freeok, freeroute, orphans, retry
from todoimpl.runner.files import INBOX
from todoimpl.runner.pipeline import LimitHitError
from todoimpl.runner.repolock import RepoLocks
from todoimpl.umbrella import children, rest
from todoimpl.umbrella.cap import Cap
from umbrellafakes import HEADER, child_text, umbrella_body

if TYPE_CHECKING:
    from pathlib import Path

CARD = "umbr0001-0"
FREE_BODY = umbrella_body(("alpha", "aaaa1111", child_text("Fix alpha"))).replace(
    HEADER, HEADER.replace("Tier: cheap", "Tier: free")
)


@pytest.fixture(autouse=True)
def _plan_out(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the plan out, every repo public and the gateway answering: only the rest rules decide."""
    monkeypatch.setattr(freeok, "public", lambda _repo: True)
    monkeypatch.setattr(freeok, "gateway_up", lambda: True)
    monkeypatch.setattr(route, "choose", lambda _root, _now: route.Choice(None, 500.0))


def _umbrella(stage: str) -> RunState:
    return RunState(task_id=CARD, stage=stage, repo=None, note_body=FREE_BODY)


def test_t2625_a_free_umbrella_resting_on_the_plan_limit_is_not_taken_by_the_free_route(
    tmp_path: Path,
) -> None:
    assert chain.choose(tmp_path, 0.0, _umbrella("paused_limit")).route is None
    assert chain.choose(tmp_path, 0.0, _umbrella("implement")).route == freeroute.FREE  # a Start still runs


def test_t2625_a_note_wakes_a_free_umbrella_resting_on_the_plan_limit(tmp_path: Path) -> None:
    (tmp_path / CARD).mkdir()
    (tmp_path / CARD / INBOX).write_text('["retry them"]', encoding="utf-8")
    assert chain.choose(tmp_path, 0.0, _umbrella("paused_limit")).route == freeroute.FREE


def test_t2625_a_retrying_child_waits_for_its_timer_unless_kuhy_asked(tmp_path: Path) -> None:
    st = RunState(task_id="aaaa1111-0", stage=retry.PAUSED, repo="kuhyx/alpha", resume_at=100.0)
    assert rest.waits(tmp_path, 50.0, st, noted=False)
    assert not rest.waits(tmp_path, 50.0, st, noted=True)
    assert not rest.waits(tmp_path, 150.0, st, noted=False)


def test_t2625_a_plan_held_child_waits_while_no_route_can_run_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    st = RunState(task_id="aaaa1111-0", stage="paused_limit", repo="kuhyx/private", resume_at=500.0)
    monkeypatch.setattr(freeok, "public", lambda _repo: False)
    assert rest.waits(tmp_path, 0.0, st, noted=True)
    st.extra[freeroute.FREE_FIRST] = True
    monkeypatch.setattr(freeok, "public", lambda _repo: True)
    assert not rest.waits(tmp_path, 0.0, st, noted=False)


def test_t2625_the_umbrella_wakes_on_the_first_retry_timer_not_the_plan_limit() -> None:
    held = RunState(task_id="a-1", stage="paused_limit", resume_at=900_000.0)
    later = RunState(task_id="a-2", stage=retry.PAUSED, resume_at=60.0)
    later.extra["retry_reason"] = "free model error: 503"
    with pytest.raises(retry.RetryLaterError) as hit:
        rest.pause({"a-1": held, "a-2": later}, 0.0)
    assert hit.value.args == (60.0, "free model error: 503")
    with pytest.raises(LimitHitError):
        rest.pause({"a-1": held, "a-3": None}, 0.0)
    rest.pause({"a-3": RunState(task_id="a-3", stage="failed")}, 0.0)  # nothing rests: no pause


def _pool(cap: int) -> children.Pool:
    pool = children.Pool.__new__(children.Pool)
    pool.detached, pool.cap = False, Cap(cap)
    pool.ctx = SimpleNamespace(locks=RepoLocks(), cancelled=lambda: False)  # type: ignore[assignment]
    pool.kids = {}
    pool.threads = {}
    pool.primed = set()
    return pool


def test_t2625_the_cap_holds_how_many_child_drives_work_at_once(tmp_path: Path) -> None:
    pool, busy, most = _pool(2), [0], [0]
    mutex = threading.Lock()

    class Kid:
        def __init__(self, cid: str) -> None:
            self.state = RunState(task_id=cid, stage="implement")
            self.ctx = SimpleNamespace(run_dir=tmp_path / cid)

        def run(self) -> None:
            with mutex:
                busy[0] += 1
                most[0] = max(most[0], busy[0])
            time.sleep(0.05)
            with mutex:
                busy[0] -= 1

    drives = []
    for i in range(6):
        cid = f"aaaa1111-{i}"
        pool.kids[cid] = SimpleNamespace(repo=f"kuhyx/r{i}")  # type: ignore[assignment]
        drives.append(threading.Thread(target=pool._drive, args=(Kid(cid),)))
    for t in drives:
        t.start()
    for t in drives:
        t.join()
    assert most[0] == 2


def test_t2625_a_child_whose_turn_survived_a_restart_never_waits_for_the_cap(tmp_path: Path) -> None:
    pool, ran = _pool(1), []
    assert pool.cap is not None
    pool.cap.take(lambda: False)  # every slot taken
    run_dir = tmp_path / "aaaa1111-0"
    run_dir.mkdir()
    orphans.write(run_dir, stem="implement-1", role="implement", pid=1)
    kid = SimpleNamespace(
        state=RunState(task_id="aaaa1111-0", stage="implement"),
        ctx=SimpleNamespace(run_dir=run_dir),
        run=lambda: ran.append(True),
    )
    pool.kids["aaaa1111-0"] = SimpleNamespace(repo="kuhyx/a")  # type: ignore[assignment]
    pool._drive(kid, held=True)  # type: ignore[arg-type]  # its slot was taken when it was primed or started
    assert ran == [True]


def test_t2625_a_cancel_lets_a_child_waiting_for_the_cap_go(tmp_path: Path) -> None:
    pool, ran = _pool(1), []
    assert pool.cap is not None
    pool.cap.take(lambda: False)
    pool.ctx = SimpleNamespace(locks=RepoLocks(), cancelled=lambda: True)  # type: ignore[assignment]
    kid = SimpleNamespace(
        state=RunState(task_id="aaaa1111-0", stage="implement"),
        ctx=SimpleNamespace(run_dir=tmp_path / "aaaa1111-0"),
        run=lambda: ran.append(True),
    )
    pool.kids["aaaa1111-0"] = SimpleNamespace(repo="kuhyx/a")  # type: ignore[assignment]
    pool._drive(kid)  # type: ignore[arg-type]
    assert ran == []


def test_t2627_a_turn_that_survived_a_restart_still_counts_against_the_cap(tmp_path: Path) -> None:
    """Live (2026-11-29): adopted turns ran beside three new ones per restart: nine pi turns, cap three."""
    pool, ran = _pool(1), []
    run_dir = tmp_path / "aaaa1111-0"
    run_dir.mkdir()
    orphans.write(run_dir, stem="implement-1", role="implement", pid=1)
    seen: list[int] = []
    assert pool.cap is not None
    cap = pool.cap
    adopted = SimpleNamespace(
        state=RunState(task_id="aaaa1111-0", stage="implement"),
        ctx=SimpleNamespace(run_dir=run_dir),
        run=lambda: seen.append(cap.busy),
    )
    pool.kids["aaaa1111-0"] = SimpleNamespace(repo="kuhyx/a")  # type: ignore[assignment]
    assert cap.take(lambda: False, force=True)  # what `start` does for an in-flight child
    pool._drive(adopted, held=True)  # type: ignore[arg-type]
    assert seen == [1]  # the adopted drive held the one slot while it ran
    assert cap.busy == 0
    cap.take(lambda: False, force=True)  # an adopted drive at work: a new one waits, then gives up on cancel
    pool.ctx = SimpleNamespace(locks=RepoLocks(), cancelled=lambda: True)  # type: ignore[assignment]
    fresh = SimpleNamespace(
        state=RunState(task_id="aaaa1111-1", stage="implement"),
        ctx=SimpleNamespace(run_dir=tmp_path / "aaaa1111-1"),
        run=lambda: ran.append(True),
    )
    pool.kids["aaaa1111-1"] = SimpleNamespace(repo="kuhyx/b")  # type: ignore[assignment]
    pool._drive(fresh)  # type: ignore[arg-type]
    assert ran == []


def test_t2627_in_flight_children_hold_their_slots_before_any_fresh_drive_starts(tmp_path: Path) -> None:
    """Live (2026-11-29): five pi turns right after a restart, cap three.

    The adopted drives counted only once each got to `take`; the fresh ones started first took every slot.
    """
    pool = _pool(2)
    pool.ctx = SimpleNamespace(locks=RepoLocks(), cancelled=lambda: False, run_dir=tmp_path)  # type: ignore[assignment]
    for i, stage in enumerate(("implement", "shipping", "implement", "implement")):
        cid = f"aaaa1111-{i}"
        kid_dir = children.children_root(tmp_path) / cid
        kid_dir.mkdir(parents=True)
        store.save(kid_dir, RunState(task_id=cid, stage=stage))
        pool.kids[cid] = SimpleNamespace(repo=f"kuhyx/r{i}", done=i == 3)  # type: ignore[assignment]
    for cid in ("aaaa1111-0", "aaaa1111-3"):
        orphans.write(children.children_root(tmp_path) / cid, stem="implement-1", role="implement", pid=1)
    assert pool.cap is not None
    pool.prime()
    pool.prime()  # a second look counts no child twice
    assert pool.cap.busy == 2  # the adopted turn and the cut Ship; the idle and the done child hold nothing
    assert pool.primed == {"aaaa1111-0", "aaaa1111-1"}
    pool.primed.discard("aaaa1111-0")  # as `start` does: that drive gives its slot back when it ends
    pool.cap.give()
    pool.unprime()  # the cut Ship never started: its slot comes back
    assert pool.cap.busy == 0
    assert pool.primed == set()


def _kid(tmp_path: Path, cid: str, run: object) -> SimpleNamespace:
    return SimpleNamespace(
        state=RunState(task_id=cid, stage="implement"), ctx=SimpleNamespace(run_dir=tmp_path / cid), run=run
    )


def test_t2643_an_in_flight_child_never_waits_for_a_sibling_that_holds_its_repo(tmp_path: Path) -> None:
    """Live (2026-11-29): leetcode-guard's adopted child held a slot for hours behind its sibling's lock."""
    pool, ran = _pool(1), []
    assert pool.cap is not None
    pool.kids = {c: SimpleNamespace(repo="kuhyx/a") for c in ("aaaa1111-0", "aaaa1111-1")}  # type: ignore[misc]
    assert pool.cap.take(lambda: False, force=True)  # primed: the adopted child's slot
    assert pool.ctx.locks.acquire("kuhyx/a", "aaaa1111-1") is None  # the sibling holds the repo
    done = threading.Thread(
        target=pool._drive, args=(_kid(tmp_path, "aaaa1111-0", lambda: ran.append(0)), True), daemon=True
    )
    done.start()
    done.join(5)
    assert not done.is_alive()
    assert ran == [0]
    assert pool.cap.busy == 0  # its slot came back: the sibling can go now


def test_t2643_a_fresh_child_gives_its_slot_back_while_an_in_flight_sibling_works_its_repo(
    tmp_path: Path,
) -> None:
    pool, order = _pool(2), []
    assert pool.cap is not None
    cap, locks = pool.cap, pool.ctx.locks
    pool.kids = {c: SimpleNamespace(repo="kuhyx/a") for c in ("aaaa1111-0", "aaaa1111-1")}  # type: ignore[misc]
    cap.take(lambda: False)
    cap.take(lambda: False)  # both slots taken: the fresh child waits for one, holding the repo
    fresh = threading.Thread(
        target=pool._drive, args=(_kid(tmp_path, "aaaa1111-1", lambda: order.append(1)),), daemon=True
    )
    fresh.start()
    while locks.free("kuhyx/a", "nobody"):  # until the fresh child holds the repo
        time.sleep(0.01)
    assert locks.acquire("kuhyx/a", "aaaa1111-0", force=True) is None  # an in-flight sibling joins the repo
    cap.give()  # a slot frees: the fresh child takes it, sees the sibling, gives it back
    deadline = time.monotonic() + 5
    while cap.busy != 1 and time.monotonic() < deadline:
        time.sleep(0.01)
    time.sleep(0.2)
    assert (order, cap.busy) == ([], 1)  # it never ran beside the sibling, and holds no slot meanwhile
    locks.release("aaaa1111-0")  # the sibling's turn is over
    fresh.join(5)
    assert order == [1]
