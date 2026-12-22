"""Scheduler the service drives: start, spec answers, Spec OK, send, ship, cancel, events."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from todoimpl import effortpick
from todoimpl.board import state as store
from todoimpl.board.parts import kuhys
from todoimpl.board.state import RunState, clip_body
from todoimpl.board.status import CYCLE_ENDS, MANUAL_STAGE
from todoimpl.board.types import MANUAL_REASON
from todoimpl.errors import marks
from todoimpl.repotask.files import mark_own
from todoimpl.repotask.start import prepare
from todoimpl.term import capped as term_capped
from todoimpl.term import driver as term_driver
from todoimpl.term import host as term_host
from todoimpl.term import keys as term_keys
from todoimpl.term import parts as term_parts
from todoimpl.term import revive as term_revive
from todoimpl.term import status as term_status
from todoimpl.term import watch as term_watch
from todoimpl.todo_mcp.model import TodoError

from . import effortswitch, jobs, modelswitch, phone, prepin, retry, stopping
from .engine import Client, Engine, default_clock
from .files import read_json
from .restart import restart_stage

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from todoimpl.repotask.model import Part
    from todoimpl.todo_mcp.items import Item

log = logging.getLogger("todoimpl.runner")
RESTARTABLE = ("failed", "cancelled")
FINAL = ("shipped", "cancelled", MANUAL_STAGE)
COUNTERS = (
    "failure_tail", "live_fixes", "check_fixes", "nudges", "nudge", "failed_stage", "resume_stage",
    "resettle", "retries", "crash_retries", "r_continues", "r_continue", "tagless_retry", "fresh",
    "ship_fixes", "deploy_fixes", "reship", "hands_nudged", "ask_grants", "ask_grant_total", "ask_forms",
    "ask_form_total", "part_nudges", "ship_resumes", "phone_update", "self_resumes", "link_nudges",
    "gate_kills", "gate_waits", "deploy_kills", "answered_backs", "proof_rounds", "proof_brief", "phone_asks",
    "implement_nudges", "drift_seen", "drift_fixes",
)  # fmt: skip
RESET = "live_fixes check_fixes nudges ship_fixes deploy_fixes reship hands_nudged".split()  # noqa: SIM905
RESET += ["ask_grants", "ask_grant_total", "ask_forms", "ask_form_total"]  # Start and Retry reset these
RESET += ["self_resumes", "link_nudges", "gate_kills", "gate_waits", "deploy_kills"]  # Ship reruns (T2340)
RESET += ["answered_backs", "proof_rounds", "proof_brief", "phone_asks", "gate_job"]  # T2376, T2467, T2522
RESET += [
    "implement_nudges",
    "drift_seen",
    "drift_fixes",
]  # the Ship-entry nudges of a run with nothing ticked


class RunnerError(Exception):
    """A refused action; `code` is a contracts error code (not_found, conflict, disabled, bad_request)."""

    def __init__(self, message: str, code: str) -> None:  # noqa: D107
        super().__init__(message)
        self.code = code
        self.message = message


class Scheduler(Engine):
    """Every start drives at once in its own thread (its terminal session, DOCS-term.md)."""

    def __init__(
        self,
        client: Client,
        root: Path | None = None,
        *,
        check_timeout: float = 600.0,
        clock: Callable[[], float] = default_clock,
    ) -> None:
        """Root defaults to `$TODOIMPL_HOME` or ~/.cache/todoImplementer."""
        super().__init__(client, root or store.run_root(), check_timeout, clock)

    def _load(self, card: str) -> RunState:
        st = store.load(self.root / card)
        if st is None:
            msg = f"{card} has no run yet: start it first"
            raise RunnerError(msg, "not_found")
        return st

    def idle(self, card: str) -> RunState:
        """Return the run of a card with no live drive; callers hold the lock."""
        if card in self._active:
            msg = f"{card} has a turn running: wait for it to end"
            raise RunnerError(msg, "conflict")
        return self._load(card)

    _idle = idle

    def busy(self, card: str) -> bool:
        """Return True while the card is queued or driving; callers hold the lock."""
        return card in self._active or card in self._queue

    cancel = stopping.cancel  # the Cancel click
    done_manually = stopping.done_manually  # kuhy did the work himself (T2064)
    set_model = modelswitch.pick  # a note naming a model, or the picker: the stage again on it
    set_effort = effortswitch.pick  # the effort picker: a live terminal session switches (b5c887e4-0)

    def mark(self, card: str, key: str, value: dict[str, Any] | None) -> None:
        """Set one `extra` key of a card's run (None drops it) under the lock the term watch writes under.

        The automatic note's overseer keeps its record so (`term/autopilot.py`).
        """
        with self._cv:
            st = store.load(self.root / card)
            if st is None:
                return
            if value is None:
                st.extra.pop(key, None)
            else:
                st.extra[key] = value
            self.save(card, st)  # it announces the change: the page refreshes

    def after_recover(self) -> None:
        """Settle a Done manually click or a model pick a restart cut; start reading the terminal sessions.

        Terminal cards whose tmux session a reboot ended resume first (`term/revive.py`).
        """
        stopping.recover(self)
        modelswitch.recover(self)
        term_revive.revive(self.root, self.bus.publish, self.clock())  # only starts tmux: no state written
        term_watch.start(self.root, self.clock, self.bus.publish, lambda: self._closed, self._cv)

    def start(self, card: str, *, auto_ship: bool | None = None, extra: dict[str, Any] | None = None) -> None:
        """Start, Restart, Retry or Hand back; a failed run (Retry, Hand back) keeps its auto-ship choice.

        `extra` goes into the run's state (the errors loop marks its cards); a new cycle forgets old marks.
        A repo card whose terminal session runs gets its new parts typed into that session (`term/parts.py`).
        """
        try:
            item = self.client.get_task(card).item
        except TodoError as exc:
            msg = str(exc)
            raise RunnerError(msg, "not_found") from exc
        if kuhys(item.title, item.parts):
            raise RunnerError(MANUAL_REASON, "disabled")
        with self._cv:
            st = store.load(self.root / card)
            if self.busy(card):
                msg = f"{card} is already running"
                raise RunnerError(msg, "conflict")
            new = (
                term_parts.unseen(st, item, self.root / card) if st and st.stage == term_driver.STAGE else []
            )
            if st is None or not new:
                self._restart(card, st, item, auto_ship=auto_ship, extra=extra)
                return
        self._send_parts(card, st, new)

    def _restart(
        self,
        card: str,
        st: RunState | None,
        item: Item,
        *,
        auto_ship: bool | None,
        extra: dict[str, Any] | None,
    ) -> None:
        """Begin the run or its next cycle and queue its drive; callers hold the lock."""
        if st is not None and st.stage not in RESTARTABLE and not (item.parts and st.stage in CYCLE_ENDS):
            msg = f"{card} already has a run ({st.stage})"
            raise RunnerError(msg, "conflict")
        if st is None or st.stage in ("cancelled", *CYCLE_ENDS):  # a repo task's next cycle
            st = st or RunState(task_id=card, stage="spec", started_at=self.clock(), repo=item.repo)
            st.auto_ship = bool(auto_ship)
            st.session_id = None  # a new cycle is a new conversation, not the cancelled one resumed
            jobs.drop(self.root / card)  # a cancelled run's job is no news to the new cycle
        if item.parts:
            prepare(st, item, self.root / card, self.clock())
        st.stage = restart_stage(st, item)
        st.error, st.last_tag, st.assignee = None, None, "claude"
        st.note_body = clip_body(item.body)
        for key in (*COUNTERS, *RESET):  # RESET: "Start and Retry reset these"
            st.extra.pop(key, None)
        st.extra.update(extra or {})
        prepin.adopt(st, self.root / card)  # a model kuhy picked before this Start (T2478)
        effortpick.adopt(st, self.root / card)  # and an effort (b5c887e4-0)
        self.save(card, st)
        mark_own(self.root / card, item)  # kuhy's card: no board hold (DOCS-tracking-allowance)
        if st.stage != "gate":
            self.enqueue(card, first=marks.is_tokenopt_run(st))  # the reset's tokenopt run goes first

    def _send_parts(self, card: str, st: RunState, new: list[Part]) -> None:
        """Type the parts the session never saw into it, then record them as given."""
        self._send_term(card, st, term_parts.text(new, self.root / card))
        with self._cv:
            if (now := store.load(self.root / card)) is not None:
                term_parts.mark(now, self.root / card, [p.key for p in new])
                self.save(card, now)

    def spec_answers(self, card: str, answers: dict[str, str]) -> None:  # noqa: D102
        with self._cv:
            st = self._idle(card)
            if st.stage != "spec_wait":
                msg = "Answers are taken only while Claude waits on spec questions"
                raise RunnerError(msg, "disabled")
            unknown = set(answers) - {q.id for q in st.spec_questions}
            if unknown:
                msg = f"No such question: {', '.join(sorted(unknown))}"
                raise RunnerError(msg, "bad_request")
            for q in st.spec_questions:
                if answers.get(q.id, "").strip():
                    q.answer = answers[q.id].strip()
            st.stage, st.last_tag = "spec", None
            self.save(card, st)
            self.enqueue(card)

    def spec_ok(self, card: str) -> None:  # noqa: D102
        with self._cv:
            st = self._idle(card)
            if st.stage != "spec_wait":
                msg = "Spec OK needs the spec stage waiting on you"
                raise RunnerError(msg, "disabled")
            if st.open_questions():
                msg = f"{len(st.open_questions())} question(s) are still open"
                raise RunnerError(msg, "disabled")
            st.extra["spec_ok"] = True
            st.stage, st.last_tag = "plan", None
            self.save(card, st)
            self.enqueue(card)

    def _route(self, st: RunState) -> None:
        """Where a note from kuhy sends a resting run: back to work in the stage that fits."""
        if st.stage == "gate":
            st.stage = "implement"
        elif st.stage == "spec_wait":
            st.stage = "spec"
            st.extra.pop("waiting_phone", None)  # a spec turn stages no phone check (T2080)
        elif st.stage == "failed":
            failed = str(st.extra.pop("failed_stage", "implement"))
            st.stage = "implement" if failed in ("shipping", "gate") else failed
        elif st.stage == retry.PAUSED:
            st.resume_at = None
        st.error, st.last_tag, st.assignee = None, None, "claude"
        for key in RESET:
            st.extra.pop(key, None)
        if st.stage in ("implement", "live_check"):  # "it is connected": the Pixel in adb is tested (T2084)
            phone.attach_if_present(st, self.root / st.task_id)

    def send(self, card: str, text: str) -> None:  # noqa: D102
        if not text.strip():
            msg = "The message is empty"
            raise RunnerError(msg, "bad_request")
        with self._cv:
            st = self._load(card)
            if st.stage in FINAL:
                msg = f"The run is {st.stage}: nothing to send to"
                raise RunnerError(msg, "disabled")
            if (
                st.stage == term_driver.STAGE
            ):  # typed into its terminal session, outside the lock (DOCS-term.md)
                term = st
            else:
                term = None
                self.push_note(card, text.strip())
                shown = {
                    "type": "activity",
                    "at": self.clock(),
                    "kind": "user",
                    "text": text.strip(),
                    "tool": None,
                }
                self.bus.publish(card, shown)
                if card not in self._active and st.stage != "shipping":
                    self._route(st)
                    self.save(card, st)
                    self.enqueue(card)
        if term is not None:
            self._send_term(card, term, text.strip())

    def _send_term(self, card: str, st: RunState, text: str) -> None:
        """Paste `text` into the card's session; an ended one resumes with it as its next prompt."""
        sid = term_status.read_term(self.root / card).get("session_id")
        try:
            if term_host.alive(card) and (not sid or term_capped.handoff(str(sid)) is None):
                term_keys.send(card, text)
            elif sid:  # ended, or capped: its pane takes no prompt and a fresh session continues it
                if term_host.alive(card):
                    term_host.kill(card)
                term_driver.resume(st, self.root / card, str(sid), text)
            else:
                msg = f"{card} has no session to resume yet"
                raise RunnerError(msg, "conflict")
        except RuntimeError as exc:
            raise RunnerError(str(exc), "conflict") from exc
        self.bus.publish(
            card, {"type": "activity", "at": self.clock(), "kind": "user", "text": text, "tool": None}
        )

    def after_drive(self, card: str) -> None:
        """Requeue a paused run at the front; reopen a resting run when a note arrived mid-turn."""
        if stopping.settle(self, card) or modelswitch.settle(self, card):  # Done manually (T2064), a pick
            return
        st = store.load(self.root / card)
        if st is None:  # pragma: no cover - a drive always saves
            return
        if st.stage in ("paused_limit", retry.PAUSED):
            self.enqueue(card, first=True)
        elif read_json(self.root / card / "inbox.json") and st.stage not in (*FINAL, "shipping"):
            self._route(st)
            self.save(card, st)
            self.enqueue(card)

    def ship(self, card: str) -> None:  # noqa: D102
        with self._cv:
            st = self._idle(card)
            if st.stage != "gate":
                msg = "Ship is offered only at the gate (a held run)"
                raise RunnerError(msg, "disabled")
            st.stage = "shipping"
            st.extra.pop("ship_resumes", None)
            self.save(card, st)
            self.enqueue(card)

    def subscribe(self, card: str, after: int = 0) -> Iterator[dict[str, Any]]:  # noqa: D102
        return self.bus.subscribe(card, after)
