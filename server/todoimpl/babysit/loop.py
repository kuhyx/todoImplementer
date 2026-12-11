"""The babysitter loop: an Opus session for every automatic or umbrella card that is stuck (T2687).

kuhy, 2026-12-08: automatic tasks "should have a CLAUDE OPUS AGENT babysitting them, that ensures that they
are ALWAYS either RUNNING or DONE, and if they are NOT running and come across any problem this agent should
FIX release pipeline process so they COME BACK TO RUNNING"; "the umbrella tasks should get their own
babysitting opus agent". It is exempt from the one-run-per-repo lock: it works in a worktree of its own.

Every `INTERVAL` the loop looks at each open umbrella card (the automatic note and kuhy's umbrellas):

- `why` says what is wrong: its run failed, needs kuhy or asks; the automatic note never started though the
  gate is open; kuhy's cancelled umbrella and a run paused for the limit are left alone.
- stuck for `GRACE` (the board's own retries go first), the gate open and fewer than `MAX_LIVE` sessions at
  work: one Opus session starts for the card (`host.py`, a unit of its own, so the deploy it does never
  kills it), in a fresh detached worktree of the board's origin/main (`<run root>/babysit/<card>/wt`).
- when it ends the board retries the card (`Scheduler.start`: an umbrella's Start restarts its failed
  children), unless its last line says only kuhy can fix it. Each try waits longer (`backoff`), up to 6 h;
  a card seen running or done again starts from zero.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from todoimpl.board import state as store
from todoimpl.board.parse import StateError
from todoimpl.board.status import CLOSED
from todoimpl.errors import marks, onenote
from todoimpl.errors.gate import Gate
from todoimpl.runner import claude, foreign, launch
from todoimpl.runner.files import read_json, write_json
from todoimpl.umbrella import note

from . import host, prompt

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from todoimpl.errors.ports import Starter
    from todoimpl.service.cards import CardTask

log = logging.getLogger("todoimpl.babysit")
INTERVAL = 300.0
GRACE = 600.0  # seconds a card is stuck before a session starts: the board's own revive goes first
MAX_LIVE = 2  # Opus sessions at once
TIMEOUT = 2 * 3600.0
BACKOFF = (1200.0, 3600.0, 3 * 3600.0, 6 * 3600.0)  # wait after the 1st, 2nd, 3rd, later try
DIR = "babysit"
STATE = "state.json"
REPO = launch.SERVER_DIR.parent  # ~/src/todoImplementer: the board's own checkout
DONE = frozenset({"shipped", "done_manually"})
NEEDS = frozenset({"failed"})
RESTS = frozenset({"paused_limit", "paused_retry", "spec_wait"})


def backoff(tries: int) -> float:
    """Return how long a card waits after its `tries`-th session before the next one."""
    return BACKOFF[min(max(tries, 1), len(BACKOFF)) - 1]


def watched(card: CardTask) -> bool:
    """Say whether a card has a babysitter: an open umbrella (the automatic note, kuhy's umbrellas)."""
    if card.status in CLOSED or not note.is_umbrella(card.body):
        return False
    return onenote.kind_of(card.body) is not None or not onenote.any_one(card.body)  # an old one-note folds


def why(root: Path, card: CardTask, gate_open: bool) -> str | None:
    """Return what keeps the card from running or done, None when nothing does (or kuhy holds it)."""
    try:
        run = store.load(store.run_dir(root, card.id))
    except StateError as exc:
        return f"its run state does not read: {exc}"
    auto = onenote.kind_of(card.body) is not None
    if run is None:
        open_ = any(not k.done for k in note.children(card.body))
        return (
            "the automatic note has open children but never started" if auto and open_ and gate_open else None
        )
    if run.stage in DONE or run.stage in RESTS or marks.PHONE_KIDS in run.extra:
        return None  # an umbrella whose children wait only for the Pixel waits; no session fixes a phone
    if run.stage == "cancelled":
        return "the automatic note was cancelled" if auto else None  # kuhy stopped his own umbrella
    if run.stage in NEEDS or run.error is not None or run.last_tag in ("Q", "A"):
        return f"its run is at {run.stage} and needs kuhy: {(run.error or run.last_tag or '').strip()[:600]}"
    return None


class Babysitter:
    """One thread, a tick every `interval` seconds (the first at once); `tick()` is the testable step."""

    def __init__(  # noqa: PLR0913 - collaborators, all injectable for tests
        self,
        root: Path,
        *,
        cards: Callable[[], Sequence[CardTask]],
        starter: Starter,
        gate: Callable[[Path, float], bool] | None = None,
        launcher: Callable[[Path, str, str], str | None] | None = None,
        clock: Callable[[], float] = time.time,
        interval: float = INTERVAL,
    ) -> None:
        """Nothing runs until tick() or start()."""
        self.root, self.cards, self.starter, self.clock, self.interval = root, cards, starter, clock, interval
        self.gate = gate or (lambda root, now: Gate().check(root, "", now) is not None)
        self.launcher = launcher or launch_session
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Start the thread (idempotent)."""
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="babysit", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """Stop the thread after its current tick."""
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                log.exception("babysit tick failed")
            self._stop.wait(self.interval)

    def _folder(self, card: str) -> Path:
        return self.root / DIR / card

    def tick(self) -> None:
        """End finished sessions (and retry their cards), then start one for each card stuck long enough."""
        now = self.clock()
        cards = [c for c in self.cards() if watched(c)]
        live = sum(self._finish(c, now) for c in cards)
        gate_open: bool | None = None
        for card in cards:
            data = read_json(self._folder(card.id) / STATE) or {}
            if data.get("running"):
                continue
            if gate_open is None:
                gate_open = self.gate(self.root, now)
            reason = why(self.root, card, gate_open)
            if reason is None:
                if data.get("since") or data.get("tries"):  # running or done again: start from zero
                    self._save(card.id, {})
                continue
            since = float(data.get("since") or now)
            ready = now - since >= GRACE and now >= float(data.get("next") or 0) and gate_open
            if not ready or live >= MAX_LIVE:
                self._save(card.id, {**data, "since": since, "why": reason})
                continue
            error = self.launcher(self._folder(card.id), card.id, prompt.brief(
                self.root, card.id, card.title, reason, REPO,
            ))  # fmt: skip
            tries = int(data.get("tries") or 0) + 1
            if error:
                log.warning("babysit %s: no session: %s", card.id, error)
                self._save(card.id, {**data, "since": since, "tries": tries, "next": now + backoff(tries)})
                continue
            log.info("babysit %s: Opus session started: %s", card.id, reason)
            self._save(card.id, {"since": since, "tries": tries, "running": now, "why": reason})
            live += 1

    def _finish(self, card: CardTask, now: float) -> int:
        """Return 1 while the card's session works; when it has ended, retry the card and return 0."""
        folder = self._folder(card.id)
        data = read_json(folder / STATE) or {}
        if not data.get("running"):
            return 0
        ended = read_json(folder / host.EXIT)
        unit = unit_name(card.id)
        if ended is None and (launch.direct() or launch.unit_active(unit) or now - data["running"] < 120):
            return 1
        verdict = last_line(folder / host.STREAM)
        tries = int(data.get("tries") or 1)
        kuhy = prompt.NEEDS_KUHY in verdict.lower()
        wait = BACKOFF[-1] if kuhy else backoff(tries)
        self._save(card.id, {**data, "running": None, "next": now + wait, "verdict": verdict, "ended": now})
        (folder / host.EXIT).unlink(missing_ok=True)
        drop_worktree(folder / "wt")
        log.info("babysit %s: session ended: %s", card.id, verdict or ended)
        if not kuhy:
            from todoimpl.runner.scheduler import RunnerError  # noqa: PLC0415 - the scheduler imports the service

            try:
                self.starter.start(card.id, auto_ship=True)
            except RunnerError as exc:
                log.warning("babysit %s: retry refused: %s", card.id, exc.message)
        return 0

    def _save(self, card: str, data: dict[str, Any]) -> None:
        folder = self._folder(card)
        folder.mkdir(parents=True, exist_ok=True)
        write_json(folder / STATE, data)


def unit_name(card: str) -> str:
    """`todoimpl-babysit-<card>`."""
    return "todoimpl-babysit-" + re.sub(r"[^A-Za-z0-9_.-]", "_", card)


def last_line(stream: Path) -> str:
    """Return the session's `BABYSIT:` verdict line from its stream-json result, "" when there is none."""
    try:
        lines = stream.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    for line in reversed(lines):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            text = str(event.get("result") or "")
            found = [ln.strip() for ln in text.splitlines() if ln.strip().startswith(prompt.VERDICT)]
            return found[-1] if found else ""
    return ""


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed argv
        ["git", "-C", str(REPO), *args],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def drop_worktree(wt: Path) -> None:
    """Remove the session's worktree (its commits are pushed or worthless)."""
    if wt.exists():
        _git("worktree", "remove", "--force", str(wt))
        shutil.rmtree(wt, ignore_errors=True)
    _git("worktree", "prune")


def launch_session(folder: Path, card: str, brief: str) -> str | None:
    """Make the worktree, write the invocation and start the host unit; return an error text or None."""
    folder.mkdir(parents=True, exist_ok=True)
    wt = folder / "wt"
    drop_worktree(wt)
    _git("fetch", "--quiet", "origin")
    made = _git("worktree", "add", "--detach", str(wt), "origin/main")
    if made.returncode != 0:
        return f"no worktree: {made.stderr.strip()[:300]}"
    home = str(Path.home())
    env = {k: v for k, v in os.environ.items() if k != claude.KEY_VAR}  # the plan login, not the API key
    env["PATH"] = f"{home}/.local/bin:{env.get('PATH', '/usr/local/bin:/usr/bin')}"
    env["TODOIMPL_BABYSIT"] = card
    argv = [
        claude.claude_bin(), "-p", brief, "--model", foreign.OPUS, "--effort", "high",
        "--permission-mode", claude.BYPASS, "--add-dir", home,
        "--output-format", "stream-json", "--verbose",
    ]  # fmt: skip
    spec = {"argv": argv, "cwd": str(wt), "env": env, "timeout": TIMEOUT}
    path = folder / host.INVOKE
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        out.write(json.dumps(spec))
    (folder / host.STREAM).unlink(missing_ok=True)
    (folder / host.EXIT).unlink(missing_ok=True)
    _pid, error = launch.start_unit(unit_name(card), folder, "todoimpl.babysit.host")
    return error or None
