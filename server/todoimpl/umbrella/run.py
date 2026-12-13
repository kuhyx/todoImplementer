"""The umbrella stage handler: rounds of free work, every child through its own pipeline, then settle.

Runs for the stages `implement` (the rounds) and `shipping` (kuhy's Ship click ships every child at its gate).
Children ship themselves when green (T1923). Rests at `gate` (a child whose Ship a restart cut waits),
`failed` (children need kuhy) or ends `shipped` (note closed).
"""

from __future__ import annotations

import logging
import threading
from dataclasses import replace
from typing import TYPE_CHECKING, cast

from todoimpl.board import state as store
from todoimpl.errors import marks
from todoimpl.runner import adopt, phone
from todoimpl.runner.files import NeedsYouError
from todoimpl.runner.pipeline import WORK_STAGES, CancelledError
from todoimpl.runner.restart import resume_ship
from todoimpl.todo_mcp.model import TodoError

from . import archived, bounce, issues, note, rest, revive, sched, scope
from . import store as ustore
from .cap import Cap
from .children import REVIVE, Pool, Ticker
from .revive import COUNTERS  # noqa: F401 - a child's bounds, read here by tests
from .rounds import files_back, run_round
from .view import child_state, rows

if TYPE_CHECKING:
    from .driver import UmbrellaDriver

log = logging.getLogger("todoimpl.runner")
REPO_POLL = 2.0
FREE_PARALLEL = 3  # children of a `Tier: free` umbrella at work at once: each runs a gate on this PC (T2623)


class Umbrella:
    """One drive of an umbrella: its children, its record, the pool of running child drives."""

    def __init__(self, d: UmbrellaDriver) -> None:  # noqa: D107
        self.d = d
        self.run_dir = d.ctx.run_dir
        self.rec = ustore.record(d.state)
        found = note.children(d.item.body, d.state.task_id.partition("-")[0])
        self.kids = {k.cid: k for k in found if not k.dropped}
        self.dropped = [k.cid for k in found if k.dropped]  # T1924: off the umbrella, never run
        self.asked: set[str] = set()  # children whose repo was checked for archived in this drive
        self.gone: list[str] = []  # children this drive dropped as archived (T2664)
        self.pool = Pool(
            d.ctx, d.fan, cast("Ticker", d.ctx.client), d.state.task_id, self.kids, self._announce
        )
        if note.tier(d.item.body) in note.DIRECT_TIERS:  # a Retry restarts them all: the cap still holds
            self.pool.cap = Cap(FREE_PARALLEL)

    def _announce(self, _cid: str) -> None:
        """Tell the page a child changed stage: it refreshes the card's counts."""
        self.d.ctx.publish({"type": "stage", "stage": self.d.state.stage})

    def sync(self) -> None:
        """Record the children in ease order (new ones appended) with the tier and done flags."""
        known = {k["id"]: k for k in self.rec["kids"]}
        ids = [*known, *(c.cid for c in note.ordered(list(self.kids.values())) if c.cid not in known)]
        self.rec["kids"] = [
            {"id": i, "repo": self.kids[i].repo, "title": self.kids[i].title, "done": self.kids[i].done}
            for i in ids
            if i in self.kids
        ]
        self.rec["tier"] = note.tier(self.d.item.body)
        self.d.save()

    def resume(self, *, retry_failed: bool) -> None:
        """Restart the drive of every unfinished child; gate children ship, Retry restarts the failed ones."""
        current = self.rec.get("current")
        held = set(current["ids"]) if current else set()  # the round in progress starts them itself
        now = self.d.ctx.now()
        for cid, kid in list(self.kids.items()):
            st = child_state(self.run_dir, cid)
            if st is None or kid.done or st.stage == "shipped" or cid in held:
                continue
            if st.stage == "shipping":  # a restart cut its Ship: it goes on past the cap after a wait (T2510)
                resume_ship(st, now)
            stuck = st.stage in ("failed", "cancelled") or st.last_tag in ("Q", "A")
            if retry_failed and stuck and self._archived(cid):  # retired since its round took it (T2688)
                continue
            if retry_failed and revive.phone_asks(st) and not phone.pixel_here():  # T2687: no idle turn
                continue
            if retry_failed and stuck and not revive.live_ship(st, ustore.child_dir(self.run_dir, cid)):
                files_back(self, kid)  # its round failed before writing plan.md and task.md (T2687)
                scope.rescope(ustore.child_dir(self.run_dir, cid))  # T2687
                revive.retried(st)
                store.save(ustore.child_dir(self.run_dir, cid), st)  # a gate child is not restarted below
            elif revive.gateway_again(st, now):  # the free models' gateway failed it, not the task (T2637)
                store.save(ustore.child_dir(self.run_dir, cid), st)
            if st.stage == "gate":  # they ship themselves (T1923)
                st.stage, st.auto_ship = "shipping", True
            if st.stage in (*WORK_STAGES, "shipping", *rest.RESTING):
                store.save(ustore.child_dir(self.run_dir, cid), st)
                if not rest.waits(self.d.ctx.root, now, st, noted=retry_failed):  # T2625
                    self.pool.start(cid, st)

    def _drop(self) -> None:
        """Stop a dropped child's turn and free its repo; the record and the rounds no longer hold it."""
        for cid in self.dropped:
            adopt.abandon(ustore.child_dir(self.run_dir, cid))
            self.d.ctx.locks.release(cid)

    def _let_go(self) -> None:
        """Free the repo locks (and wait marks) of children that never started or have ended."""
        for cid in self.kids:
            self.d.ctx.locks.release(cid)

    def pending(self) -> list[str]:
        """Return the children no round took yet, in ease order."""
        taken = ustore.taken(self.rec)
        return [k["id"] for k in self.rec["kids"] if not k["done"] and k["id"] not in taken]

    def claim(self, width: int) -> list[str]:
        """Take the next `width` children, easiest first, whose repo is free (their lock is taken here)."""
        locks = self.d.ctx.locks
        batch: list[str] = []
        for cid in self.pending():
            if (
                len(batch) < width
                and not self._archived(cid)
                and not self._kuhy_first(cid)
                and locks.acquire(self.kids[cid].repo, cid) is None
            ):
                batch.append(cid)
        return batch

    def _kuhy_first(self, cid: str) -> bool:
        """Say whether an automatic child waits for kuhy's own tasks (T2687): a run of his, his repo task."""
        if self.rec.get("tier") != note.SONNET_TIER:
            return False
        from todoimpl.errors import userfirst  # noqa: PLC0415 - errors imports the umbrella package

        why = userfirst.blocked(self.d.ctx.root, self.kids[cid].repo, self.d.ctx.now())
        if why is not None and self.rec.get("waits") != why:
            self.rec["waits"] = why
            self.d.activity(why)
        return why is not None

    def _width(self) -> int:
        """Return how many children the next round may take: the ramp's width, or free slots (T2623)."""
        if self.rec.get("tier") not in note.DIRECT_TIERS:
            return int(self.rec["width"])
        return max(0, FREE_PARALLEL - self.pool.live())  # no manager paces a free round: the pool does

    def _archived(self, cid: str) -> bool:
        """Drop a child whose repo is archived (asked once a drive): box `[-]`, out of the record."""
        if cid in self.asked:
            return False
        self.asked.add(cid)
        kid = self.kids[cid]
        if not archived.archived(kid.repo):
            return False
        try:
            cast("Ticker", self.d.ctx.client).tick_child(self.d.state.task_id, kid.label, mark="-")
        except TodoError as exc:  # dropped for this drive anyway; the next drive asks again
            log.warning("dropping %s: %s", kid.repo, exc)
        self.d.activity(f"{kid.repo}: archived, dropped")
        self.gone.append(cid)
        del self.kids[cid]
        self.rec["kids"] = [k for k in self.rec["kids"] if k["id"] != cid]
        self.d.save()
        return True

    def _drop_retired(self) -> None:
        """Drop each failed child whose repo was retired before the card asks kuhy (T2687: logo-review)."""
        for cid in list(self.kids):
            st = child_state(self.run_dir, cid)
            if st is not None and st.stage in ("failed", "cancelled") and not self.kids[cid].done:
                self._archived(cid)

    def go(self) -> str | None:
        """Run the whole umbrella drive; return the next stage."""
        d = self.d
        d.state.extra.pop(marks.PHONE_KIDS, None)  # a drive works: it no longer rests on the Pixel (T2687)
        shipping = d.state.stage == "shipping"
        retry_failed = bool(d.state.extra.pop("retry_children", False))
        if notes := d.ctx.inbox():  # every drive empties the inbox, or the Scheduler requeues it (T2397)
            sched.forward(self.run_dir, [c for c, k in self.kids.items() if not k.done], notes)
            retry_failed = True
        self.sync()
        self._drop()
        self.pool.prime()  # in-flight children hold their slots before a fresh drive takes one (T2627)
        try:
            self.resume(retry_failed=retry_failed)
            if self.rec.get("current"):
                run_round(self, None)
            looked = d.ctx.now()
            while not shipping and self.pending() and not d.ctx.cancelled():
                if batch := self.claim(self._width()):
                    run_round(self, batch)
                    continue
                if d.ctx.now() - looked >= REVIVE:  # T2668: siblings' retry timers end while it waits
                    rest.revive(self.pool)
                    looked = d.ctx.now()
                threading.Event().wait(REPO_POLL)  # every pending child waits on its repo's other run
        finally:
            self.pool.wait(rest.revive)  # never leave child threads behind: the next drive would start them
            self.pool.unprime()
            self._let_go()
        if self.pool.detached:
            raise adopt.Detached
        if d.ctx.cancelled():  # the children stopped because kuhy cancelled: that is not "children need you"
            raise CancelledError
        return self.settle()

    def settle(self) -> str | None:
        """Close the note when every child is done; else pause or ask kuhy."""
        d = self.d
        self._drop_retired()
        found, _ = rows(self.run_dir, d.state, live=False, limit_until=None)
        if not found and not self.kids and (self.dropped or self.gone):
            return self._close_empty()  # every child dropped (archived repos): nothing is left to do (T2664)
        if not found:
            msg = "The umbrella lists no children (`## kuhyx/<repo> (<id8>)` sections)"
            raise NeedsYouError(msg, "run_failed")
        states = {r["id"]: child_state(self.run_dir, r["id"]) for r in found}
        rest.pause(states, d.ctx.now())
        needy = [r for r in found if r["status"] != "done"]
        unverified = [r for r in found if r["status"] == "done" and bounce.unverified(states[r["id"]])]
        if needy and revive.children(self.run_dir, d.ctx.now()):  # board work after all: no Needs you (T2511)
            return "implement"
        if needy or unverified:  # T1953: say what each child waits for; T1955: done needs green checks
            last = {str(row.get("child")): str(row.get("symptom", "")) for row in issues.read(self.run_dir)}
            what = [(r, bounce.needs(states[r["id"]], last.get(r["repo"], ""))) for r in needy]
            what += [(r, "checks not green") for r in unverified]
            held = [(r["repo"], why) for r, why in what if bounce.undeployed(states[r["id"]])]  # T1967
            need = [(r["repo"], why) for r, why in what if not bounce.undeployed(states[r["id"]])]
            if not unverified and revive.phone_rest(d.state, [states[r["id"]] for r in needy], d.ctx.now()):
                raise NeedsYouError(bounce.phone_summary(len(found), [*need, *held]), "run_failed")  # T2687
            raise NeedsYouError(bounce.summary(len(found), need, held), "run_failed")
        return self._close(states)

    def _grown(self) -> bool:
        """Say whether the note gained an open child since this drive read it (the errors loop adds them).

        The drive keeps the item it started with; the next pass of the stage loop reads the note again.
        """
        d, id8 = self.d, self.d.state.task_id.partition("-")[0]
        try:
            body = cast("Ticker", d.ctx.client).get_task(d.state.task_id).body
        except TodoError as exc:
            log.warning("umbrella %s: note not read again before closing: %s", id8, exc)
            return False
        if not any(not k.done and k.cid not in self.kids for k in note.children(body, id8)):
            return False
        d.item = replace(d.item, body=body)
        d.activity("new children were added to the note: working them before closing")
        return True

    def _close_empty(self) -> str:
        """Close a note whose every child was dropped (`[-]`), unless new children came in (T2664).

        Live, 2026-12-05: after a reboot the errors loop filed archived repos' no-limit reds on three new free
        notes; each drive dropped them all, and each card sat in Needs you: "The umbrella lists no children".
        """
        d = self.d
        if self._grown():
            return "implement"
        n = len(self.dropped) + len(self.gone)
        why = f"Umbrella done: all {n} children were dropped (archived repos or [-]), nothing is left."
        try:
            d.ctx.client.close_task(d.state.task_id, why)
        except TodoError as exc:
            msg = f"Every child was dropped but closing the umbrella note failed: {exc}"
            raise NeedsYouError(msg, "run_failed") from exc
        d.state.ship = {"commit": "", "closed_at": d.ctx.now()}
        return "shipped"

    def _close(self, states: dict[str, store.RunState | None]) -> str:
        d = self.d
        if self._grown():
            return "implement"
        lines = [f"Umbrella done: {len(states)} children."]
        for cid, st in states.items():
            shipped = (st.ship or {}).get("commit") if st is not None else None
            lines.append(f"{self.kids[cid].repo}: {str(shipped)[:12] if shipped else 'closed'}")
        try:
            d.ctx.client.close_task(d.state.task_id, "\n".join(lines))
        except TodoError as exc:
            msg = f"Every child is done but closing the umbrella note failed: {exc}"
            raise NeedsYouError(msg, "run_failed") from exc
        d.state.ship = {"commit": "", "closed_at": d.ctx.now()}
        return "shipped"


def run(d: UmbrellaDriver) -> str | None:
    """Stage handler for an umbrella note's `implement` and `shipping` stages."""
    return Umbrella(d).go()
