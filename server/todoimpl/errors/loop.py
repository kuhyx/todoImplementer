"""The errors loop: one ticket per open error, and its card is started when the gate says so.

Per tick: (1) tell sources about shipped fixes (`settle`), (2) for each open record make, find or update its
ticket, (3) start at most ONE card whose tickets are not started yet (`gate.Gate`). Cards that were skipped
because usage was high are looked at again on every tick, so they start after the weekly reset.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import TYPE_CHECKING, Any

from todoimpl import notesize
from todoimpl.board import state as store
from todoimpl.board.parse import StateError
from todoimpl.board.status import CYCLE_ENDS
from todoimpl.http.backend import BackendError
from todoimpl.http.newtask import NewTask
from todoimpl.runner import freeok
from todoimpl.stall.report import is_stall
from todoimpl.todo_mcp.model import TodoError

from . import autotwin, idle, ledger, offfree, onenote, repair, route, settle, ticket, twin, userfirst
from . import program as dart
from . import sources as sources_mod
from .gate import Gate
from .marks import KEY
from .ports import Creator, Starter, Tasks

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence
    from pathlib import Path

    from todoimpl.service.cards import CardTask

    from .record import AppError

log = logging.getLogger("todoimpl.errors")
INTERVAL = 60.0
MAX_STARTS = 3  # starts per ticket: a part the session never ticks must not loop forever
MISSING_TICKS = 2  # ticks a ticket may be gone before it counts as closed by hand (a Ship may be closing it)


def _order(keys: list[str]) -> int:
    if any(is_stall(key) for key in keys):
        return idle.STALL
    return idle.APP if idle.app_only(keys) else idle.BOARD


class ErrorLoop:
    """One thread, a tick every `interval` seconds (the first at once); `tick()` is the testable step."""

    def __init__(  # noqa: PLR0913 - collaborators, all injectable for tests
        self,
        root: Path,
        *,
        cards: Callable[[], Sequence[CardTask]],
        tasks: Tasks,
        creator: Creator,
        starter: Starter,
        gate: Gate | None = None,
        sources: Callable[[], Sequence[sources_mod.Source]] = sources_mod.configured,
        refresh: Callable[[], object] = lambda: None,
        clock: Callable[[], float] = time.time,
        interval: float = INTERVAL,
        reds: onenote.Ports | None = None,
        free: Callable[[str], bool] = lambda body: freeok.free_umbrella(body) and freeok.gateway_up(),
    ) -> None:
        """Nothing runs until tick() or start(); `reds`: what the fold onto the one no-limit note uses."""
        self.root, self.cards, self.tasks, self.creator, self.starter = root, cards, tasks, creator, starter
        self.gate, self.sources, self.refresh = gate or Gate(), sources, refresh
        self.clock, self.interval, self.reds, self.free = clock, interval, reds or onenote.Ports(), free
        self._new_reds: dict[str, list[tuple[AppError, onenote.Entry, str]]] = {}  # route -> new children
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Start the thread (idempotent)."""
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="app-errors", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """Stop the thread after its current tick."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(10)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                log.exception("app-errors tick failed")
            self._stop.wait(self.interval)

    def tick(self) -> None:
        """Settle shipped fixes, keep one ticket per open error, then start at most one card."""
        built = dart.find()
        if built is None:
            self._tickets()
        else:  # a run that failed is tried again: two sides never file the same error
            dart.run(built, self.root)
        userfirst.write(self.root, list(self.cards()))  # what the automatic note waits for (T2687)
        if built is None:  # misplaced tickets leave
            offfree.evict(self.root, list(self.cards()), self.tasks, self.reds.retire)
        self._start_one(list(self.cards()))

    def _tickets(self) -> None:
        """Do in Python what `errors_tick` does: the way back (`runner/dartside.py`)."""
        found = sources_mod.records(self.sources())
        settle.settle(self.root, settle_owners([source for source, _ in found], self.sources()))
        cards = list(self.cards())
        for _source, record in found:
            if record.open:
                self._track(record, cards)
        self._file_reds()
        repair.fold(self.root, list(self.cards()), self.tasks)  # twins made before T2570
        offfree.archived(self.root, list(self.cards()), self.tasks)  # an archived repo's: not tracked (T2641)
        for kind in onenote.KINDS:  # every automatic ticket on ONE note (T2687)
            onenote.fold(self.root, list(self.cards()), self.tasks, self.reds, kind)

    def _untracked(self, record: AppError, entry: dict[str, Any] | None) -> bool:
        """Say whether the record's repo is archived: its entry goes, `offfree.archived` closes its ticket."""
        if route.of_key(record.repo, record.key) != route.ARCHIVED:
            return False
        if entry is not None:
            ledger.drop(self.root, record.key)
        return True

    def _track(self, record: AppError, cards: Sequence[CardTask]) -> None:
        entry = ledger.load(self.root).get(record.key)
        if self._untracked(record, entry):
            return
        state = entry.get("state") if entry else None
        if state == "shipped":
            return  # the source is told first (settle), on the next tick
        if entry is not None and state == "fixed":
            if (fixed := settle.reopens(entry, record)) is None:
                return
            ledger.drop(self.root, record.key)
            self._create(record, fixed)
            return
        found = ticket.find(cards, record.key)
        if entry is None:
            if found is None:
                self._create(record, None)
            else:  # the ledger was lost: take the ticket the board already has
                self._adopt(record, found)
        elif found is None:
            self._missing(record, entry)
        else:
            if entry.get("missing"):
                ledger.put(self.root, record.key, missing=0)
            if entry.get("count") != record.count:
                self._seen(record, found)

    def _put(self, record: AppError, title: str, **fields: object) -> None:
        ledger.put(self.root, record.key, state="ticket", repo=record.repo, title=title, **fields)

    def _create(self, record: AppError, regression: int | None) -> None:
        title, body = ticket.title(record), ticket.body(record, regression=regression)
        where = route.of_key(record.repo, record.key)
        if where == route.AUTO:  # on the one automatic note (T2687)
            try:  # the todo app, not the board's cache, says whether a child already holds it (T2570)
                held = autotwin.join(self.tasks, self.root, record, body)
            except TodoError as exc:
                log.warning("error %s: no ticket made: %s", record.key, exc)
                return
            if held is not None:
                self._put(record, held, count=0, starts=0, missing=0)
                return
            self._new_reds.setdefault(where, []).append(
                (record, onenote.entry(record.repo, title, body), title)
            )
            return
        try:  # the todo app, not the board's cache, says whether a part already holds it (T2570)
            if (held := twin.join(self.tasks, record, body)) is not None:
                self._put(record, held, count=0, starts=0, missing=0)
                return
            # filed low: it never raises the priority kuhy gave the note (T2582)
            self.creator.create(NewTask(record.repo, title, body, (), priority=ticket.PRIORITY))
        except TodoError as exc:
            log.warning("error %s: no ticket made: %s", record.key, exc)
            return
        except BackendError as exc:  # a twin title, or the todo app is down: the next tick tries again
            log.warning("error %s: no ticket made: %s", record.key, exc.message)
            return
        self._put(record, title, count=record.count, starts=0, missing=0)

    def _file_reds(self) -> None:
        """Put the tick's new children on their one notes, one write each (the CLI makes one if absent)."""
        new, self._new_reds = self._new_reds, {}
        for kind in onenote.KINDS:
            reds = new.get(kind.route, [])
            if not reds:
                continue
            groups = autotwin.group([(r.app, red) for r, red, _t in reds])  # one child per issue (T2570)
            entries = [autotwin.merged([reds[n][1] for n in members]) for members in groups]
            try:
                made = onenote.file(self.tasks, self.root, entries, self.reds.create, kind)
                have = onenote.held(self.tasks.get_task(made).body) if made else set()
            except TodoError as exc:  # the todo app is down, or the CLI failed: the next tick tries again
                log.warning("%d %s tickets: no ticket made: %s", len(reds), kind.route, exc)
                continue
            for record, _red, title in reds:  # one the full note has no room for is filed on a later tick
                if record.key in have:
                    self._put(record, title, count=record.count, starts=0, missing=0)

    def _adopt(self, record: AppError, found: ticket.Found) -> None:
        self._put(record, found.title, count=0, starts=0, missing=0)
        self._seen(record, found)

    def _missing(self, record: AppError, entry: dict[str, Any]) -> None:
        """Handle a part not on the board: closed by hand (make a new one) or closing now (wait a tick)."""
        gone = int(entry.get("missing", 0)) + 1
        if gone < MISSING_TICKS:
            ledger.put(self.root, record.key, missing=gone)
            return
        ledger.drop(self.root, record.key)
        self._create(record, None)

    def _seen(self, record: AppError, found: ticket.Found) -> None:
        """Rewrite the part's `Seen:` line (only when it differs) and remember the count."""
        try:
            note = self.tasks.get_task(found.note)
            body = ticket.regoal(note.body) or note.body  # a pre-T2651 goal line goes when it is seen again
            text = ticket.refresh(body, record.key, ticket.seen(record)) or (
                body if body != note.body else None
            )
            # T2669: the todo app refuses what does not fit
            if text is not None and not notesize.fits_note(note.title, text):
                log.info(
                    "error %s: Seen line not rewritten: note %s is over the 15 KB cap", record.key, found.note
                )
            elif text is not None:
                self.tasks.update_task(found.note, body=text)
        except TodoError as exc:
            log.warning("error %s: count not updated: %s", record.key, exc)
            return
        ledger.put(self.root, record.key, count=record.count)

    def _wanted(self, cards: Sequence[CardTask]) -> dict[str, list[tuple[str, ticket.Found]]]:
        """Return card id -> its tickets that may still start (open part, fewer than MAX_STARTS), by key."""
        wanted: dict[str, list[tuple[str, ticket.Found]]] = {}
        for key, entry in ledger.load(self.root).items():
            if entry.get("state") != "ticket" or int(entry.get("starts", 0)) >= MAX_STARTS:
                continue
            if (found := ticket.find(cards, key)) is not None:
                wanted.setdefault(found.card, []).append((key, found))
        return wanted

    def _resting(self, card: str) -> bool:
        """Say whether the card has no run, or one whose cycle shipped with parts left."""
        try:
            run = store.load(self.root / card)
        except StateError:
            return False
        return run is None or run.stage in CYCLE_ENDS

    def _start_one(self, cards: Sequence[CardTask]) -> None:
        from todoimpl.runner.scheduler import RunnerError  # noqa: PLC0415 - the scheduler imports the service

        now = self.clock()
        data = ledger.load(self.root)
        # A stall ticket (DOCS-errors-stalls.md, "Stalls") goes first, behind the usage gate like every automatic
        # card (kuhy, 2026-12-24); then the board's other tickets; other apps' reports last, and only on an idle board
        # (T2582).
        wanted = sorted(self._wanted(cards).items(), key=lambda kv: _order([k for k, _f in kv[1]]))
        for card, parts in wanted:
            keys = [key for key, _found in parts]
            if not self._resting(card) or (idle.app_only(keys) and idle.busy(self.root, card)):
                continue
            repo = str(data[keys[0]]["repo"])
            reason = self.gate.check(self.root, repo, now)
            if reason is None:
                continue
            try:
                self.starter.start(
                    card, auto_ship=True, extra={KEY: {"reason": reason, "keys": keys, "at": now}}
                )
            except RunnerError as exc:
                log.warning("app error card %s not started: %s", card, exc.message)
                continue
            for key in keys:
                ledger.put(self.root, key, starts=int(data[key].get("starts", 0)) + 1)
            return


def settle_owners(*groups: Iterable[sources_mod.Source]) -> dict[str, sources_mod.Source]:
    """Return one source per app for `settle`: the one with a resolve or build hook when an app has several.

    kartka has two sources (its own state file with both hooks, and a plain contract file). A plain last-wins
    dict let the hookless one settle kartka's fixes: never resolved at the source, `fixed_build` always 0.
    """
    out: dict[str, sources_mod.Source] = {}
    for group in groups:
        for source in group:
            have = out.get(source.app)
            if have is None or ((source.resolve or source.build) and not (have.resolve or have.build)):
                out[source.app] = source
    return out
