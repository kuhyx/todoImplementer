"""The overseer: the automatic note runs on its own, with no click from kuhy (T2687, kuhy 2026-12-14).

kuhy, 2026-12-14, on the automatic note resting in Finished with 30 open tickets: "those are automatic
sessions they should work fully automatic, maybe with a babysitting opus session overseeing them all and
fixing those issues but they should work like 'dark software factory': completely without me interfering
with them". They stay terminal sessions ("it is ok that they are a terminal session, I asked for it").

Every `INTERVAL` seconds, for each open automatic note (`board/autorun.py`) whose card is at stage `term`:

- its session works, or it or a subagent of it wrote in the last `GRACE` s (a Stop hook, a handoff or a
  background agent goes first): nothing. A `kuhy` mark is dropped once the session works again (he answered).
- it rests and no box is open: the note closes as done, read fresh first so a ticket filed since is never
  swept up; that ends the session, and the next ticket starts a new note (errors/onenote.py).
- it works over the day's cap: it is told once to commit and end its turn, and `HALT` s later Escape stops it. A
  turn that began after it rested over the cap is kuhy's own and goes on.
- it rests over the day's cap (`hold.auto_waits`) and no free credits pay: nothing is sent until the cap lifts.
- it rests with open boxes, and its wait (`BACKOFF`) is over: Opus, in a tool-less one-shot, reads the open
  tickets and the session's last reply and writes the next message, which the board types in (Send; an ended
  session resumes with it). `WAIT` sends nothing (a job of the session still runs); `KUHY: <what>` marks the
  card Needs you with that one thing. Each nudge after which no box closed waits longer, up to 6 h; it never
  gives up, so the card is always running or done.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from todoimpl import modelfeed
from todoimpl.board import autorun
from todoimpl.board import state as store
from todoimpl.board.parse import StateError
from todoimpl.board.status import CLOSED, TERM, TERM_STAGE, term_kind
from todoimpl.credits import route
from todoimpl.errors import close as errors_close
from todoimpl.runner import oneshot
from todoimpl.usage import hold

from . import keys, runon, status

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from todoimpl.service.cards import CardTask

log = logging.getLogger("todoimpl.autopilot")
INTERVAL = 30.0
GRACE = 180.0  # seconds of quiet (session and subagents) before the overseer acts
BACKOFF = (0.0, 600.0, 1800.0, 3600.0, 3 * 3600.0, 6 * 3600.0)  # wait after 0, 1, 2, ... fruitless nudges
TIMEOUT = 300.0
WAIT = "WAIT"
KUHY = "KUHY:"
HALT = 900.0  # seconds a turn over the day's cap has to end by itself before Escape stops it
SETTLE = 60.0  # writes this long after the Escape are a new turn
JITTER = 3600.0  # the plan's reset instant moves by less than this between readings
WRAP = (
    "The board's usage cap for today is reached (kuhy's rule). Start nothing new: finish the step you are in, commit"
    " what works, and end your turn now, whatever a Stop hook asks. The board sends you on at {when}."
)
TICKET = 600  # characters of each open ticket's text in the brief
TICKETS = 40  # open tickets listed in the brief


class OverseerError(Exception):
    """The Opus one-shot gave no message."""


def backoff(fruitless: int) -> float:
    """Return how long after the last nudge the next one may go, after `fruitless` nudges closed no box."""
    return BACKOFF[min(max(fruitless, 0), len(BACKOFF) - 1)]


def brief(root: Path, card: CardTask, kind: str, reply: str, said: str) -> str:
    """Return the Opus prompt: the open tickets, the session's last reply, what the overseer said last."""
    boxes = autorun.open_boxes(card.body)
    rows = []
    for kid in boxes[:TICKETS]:
        text = _ticket(root, kid.key, kid.text).strip().replace("\n", " ")
        rows.append(f"- {kid.repo} ({kid.label}): {text[:TICKET]}")
    if len(boxes) > TICKETS:
        rows.append(f"- ... and {len(boxes) - TICKETS} more")
    state = "has exited (your message resumes it)" if kind == "ended" else "has ended its turn"
    return "\n".join(
        [
            f"You oversee the automatic card {card.id} of kuhy's todo board: {card.title!r}.",
            "",
            "kuhy's rule (2026-12-14): automatic tasks run like a dark software factory, completely without",
            "him. A Claude Code session works this card's tickets in a terminal, with full tools. Its session",
            f"{state}, but {len(boxes)} ticket(s) are still open. You write the next message typed into it,",
            "as kuhy would, so it keeps going without him.",
            "",
            "Open tickets (repo (box label): ticket):",
            *rows,
            "",
            "How a ticket closes (the session knows this from its first prompt):",
            errors_close.hint(card.id, root),
            "",
            "The session's last reply:",
            "<<<",
            reply.strip() or "(none)",
            ">>>",
            "",
            f"Your last message to it: {said.strip()[:1500] or '(none yet)'}",
            "",
            "Write the message. Rules:",
            "- It asked something: answer with a decision (the option that ships a correct fix with the least",
            "  risk). Never ask kuhy and never tell it to wait for him.",
            "- It says tickets are done but their boxes are open: have it check each is pushed and deployed,",
            "  then run the close command with their labels.",
            "- It stopped short (a plan, a report, a summary): tell it to go on with the open tickets, name the",
            "  next ones, and keep going until every box is ticked.",
            "- A ticket that is a duplicate, already fixed, or from a source that is gone: have it verify that",
            "  and close it. A ticket stuck on the board's own pipeline (~/src/todoImplementer): have it fix",
            "  the pipeline, per that repo's CLAUDE.md.",
            "- Your last message got no progress: try a different angle, not the same words.",
            f"- It waits on a background agent or job of its own that still runs: reply exactly `{WAIT}`.",
            "- Only when nothing in software can do it (a password only kuhy has, his phone in his hand):",
            f"  reply `{KUHY} <the one thing he must do>`.",
            "Reply with the message itself only, no preamble.",
        ]
    )


def _ticket(root: Path, key: str, fallback: str) -> str:
    """Return an automatic child's whole ticket text (`<root>/auto-tickets/<key>.md`), else its note text."""
    try:
        return (root / "auto-tickets" / f"{key}.md").read_text(encoding="utf-8")
    except OSError:
        return fallback


def opus(root: Path) -> Callable[[str], str]:
    """Return the default decider: a narrow, tool-less Opus one-shot whose cost is recorded."""

    def decide(prompt: str) -> str:
        return oneshot.run(
            prompt,
            model=modelfeed.newest("opus"),
            kind="autopilot",
            root=root,
            timeout=TIMEOUT,
            error=OverseerError,
        )

    return decide


class Autopilot:
    """One thread, a look every `interval` seconds; `tick()` is the testable step."""

    def __init__(  # noqa: PLR0913 - collaborators, all injectable for tests
        self,
        root: Path,
        *,
        cards: Callable[[], Sequence[CardTask]],
        send: Callable[[str, str], None],
        close: Callable[[str], bool],
        mark: Callable[[str, str, dict[str, Any] | None], None],
        decide: Callable[[str], str] | None = None,
        halt: Callable[[str], None] = keys.escape,
        clock: Callable[[], float] = time.time,
        interval: float = INTERVAL,
    ) -> None:
        """`close(card)` closes a note with no open box (False when a fresh read finds one); nothing runs yet."""
        self.root, self._cards, self._send, self._close, self._mark = root, cards, send, close, mark
        self._decide, self._halt = decide or opus(root), halt
        self._clock, self._interval = clock, interval
        self._stop = threading.Event()

    def start(self) -> threading.Thread:
        """Start the daemon thread."""
        thread = threading.Thread(target=self._loop, name="autopilot", daemon=True)
        thread.start()
        return thread

    def stop(self) -> None:
        """End the loop after its current look."""
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(self._interval):
            self.tick()

    def tick(self) -> None:
        """Look at every open automatic note once."""
        for card in self._cards():
            if card.status in CLOSED or not autorun.automatic(card.body):
                continue
            try:
                self.look(card)
            except Exception:
                log.exception("autopilot look at %s failed", card.id)

    def look(self, card: CardTask) -> str:
        """Move one automatic card on; return what it did (a word for the log and the tests)."""
        try:
            st = store.peek(store.run_dir(self.root, card.id))
        except StateError:
            return "unreadable"
        if st is None or st.stage != TERM_STAGE:
            return "not a session"
        now, kind, rec = self._clock(), term_kind(st), autorun.record(st.extra)
        view = st.extra.get(TERM)
        transcript = view.get("transcript") if isinstance(view, dict) else None
        wrote, halted = status.last_write(transcript), float(rec.get("halted") or 0.0)
        if halted and (kind in autorun.RESTS or wrote > halted + SETTLE):  # its turn ended, or a new one began
            halted, rec = 0.0, {**rec, "halted": None, "asked": None}
            self._mark(card.id, autorun.KEY, rec)
        elif kind == "working" and not halted and (did := self._over_cap(card.id, rec, now)):
            return did
        if (kind not in autorun.RESTS and not halted) or now - wrote < GRACE:
            if rec.get("kuhy") and kind == "working":  # he answered: the overseer takes over again
                self._mark(card.id, autorun.KEY, {**rec, "kuhy": None})
            return "working"
        if rec.get("kuhy"):
            return "waits on kuhy"
        boxes = autorun.open_boxes(card.body)
        if not boxes:
            return "closed" if self._close(card.id) else "a box opened"
        fruitless = int(rec.get("fruitless", 0)) if len(boxes) >= int(rec.get("open", len(boxes) + 1)) else 0
        if now < float(rec.get("at", 0.0)) + backoff(fruitless):
            return "waits"
        if hold.auto_waits(self.root, now) and not self._on_credits(card.id, kind, now):
            if rec.get("asked") and not halted or not self._noted(rec, now):  # the card's line says when it lifts
                self._mark(card.id, autorun.KEY, {**rec, "cap": hold.until(self.root, now), "asked": None})
            return "over the cap"
        return self._nudge(card, kind, transcript, rec, len(boxes), fruitless, now)

    def _noted(self, rec: dict[str, Any], now: float) -> bool:
        """Say whether the record already names the cap that holds now."""
        return abs(float(rec.get("cap") or 0.0) - float(hold.until(self.root, now) or 0.0)) < JITTER

    def _over_cap(self, card: str, rec: dict[str, Any], now: float) -> str:
        """End a working turn that runs over the day's cap: ask once, Escape after `HALT`; "" = let it work."""
        if not hold.auto_waits(self.root, now) or self._on_credits(card, "working", now):
            return ""
        asked, noted = float(rec.get("asked") or 0.0), self._noted(rec, now)
        if noted and not asked:
            return ""  # it rested over this cap already: kuhy started this turn
        if not noted:
            lifts = hold.until(self.root, now)
            self._send(card, WRAP.format(when=time.strftime("%a %H:%M", time.localtime(lifts))))
            self._mark(card, autorun.KEY, {**rec, "cap": lifts, "asked": now})
            return "asked to stop"
        if now - asked < HALT:
            return "wraps up"
        self._halt(card)
        self._mark(card, autorun.KEY, {**rec, "halted": now})
        log.info("autopilot: stopped the turn of %s over the day's cap", card)
        return "stopped"

    def _on_credits(self, card: str, kind: str, now: float) -> bool:
        """Say whether the free API credits would pay the session's next turn: it runs on them, or resumes on them."""
        if route.choose(self.root, now).route != route.CREDITS:
            return False
        return kind == "ended" or (store.run_dir(self.root, card) / runon.REPL).exists()

    def _nudge(  # noqa: PLR0913 - one nudge's facts
        self, card: CardTask, kind: str, transcript: str | None, rec: dict[str, Any], count: int, fruitless: int,
        now: float,
    ) -> str:  # fmt: skip
        """Ask Opus for the next message and type it in; record the nudge whatever came of it."""
        said = str(rec.get("said") or "")
        new = {"at": now, "open": count, "fruitless": fruitless + 1, "said": said, "kuhy": None}
        new["next"] = now + backoff(fruitless + 1)
        try:
            text = self._decide(brief(self.root, card, kind, status.last_reply(transcript), said)).strip()
        except OverseerError as exc:
            log.warning("autopilot: no message for %s: %s", card.id, exc)
            self._mark(card.id, autorun.KEY, {**new, "error": str(exc)[:300]})
            return "no message"
        if text.startswith(KUHY):
            self._mark(card.id, autorun.KEY, {**new, "kuhy": text.removeprefix(KUHY).strip() or text})
            return "kuhy"
        if text == WAIT or not text:
            self._mark(card.id, autorun.KEY, new)
            return "wait"
        try:
            self._send(card.id, text)
        except (
            Exception
        ) as exc:  # tmux refused, or the run moved on: the next look after the wait tries again
            log.warning("autopilot: could not type into %s: %s", card.id, exc)
            self._mark(card.id, autorun.KEY, {**new, "error": f"send failed: {exc}"[:300]})
            return "send failed"
        self._mark(card.id, autorun.KEY, {**new, "said": text[:2000]})
        log.info("autopilot: nudged %s (%d open, %d fruitless before)", card.id, count, fruitless)
        return "sent"
