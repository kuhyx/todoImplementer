"""What a card's terminal session does now, read from its transcript and `term.json` (DOCS-term-status.md).

Kinds, the first that fits wins:
- `ended`: the session's `claude` exited (the pane is dead); Send resumes it. One that something killed is
  `cut` instead (`term/revive.py`, added by the watch): it resumes by itself.
- `blocked`: `STARTUP` s after the start no hook has run: Claude Code waits at a dialog of its own (trust,
  login, an API key) that nobody in the pane answers; the text is what the pane shows (7d988c9f-0 sat 5 h
  as Working at "trust this folder?"). So does a session that ended with nothing new in the pane `STARTUP` s
  on: the next `claude` never got to its SessionStart (8c36dae9-0 read "says done" at "Trust this
  repository?", 2026-12-24). At a plain yes or no (`term/asking.py`) the card has Allow and Deny.
- `lost`: `STARTUP` s after the start its transcript is nowhere, so nothing says what it does; the text is what
  the pane shows (c37edd04-0 read as Working for 9 h, 2026-12-23). One that has had no prompt since its start
  lost nothing, it wrote nothing yet: `needs` (21b9c44a-0, 2026-12-24), or `blocked` at a dialog.
- `limit`: the turn stopped on the plan limit; his `autoContinueAtUsageLimit` resumes it.
- `working`: a prompt has no `turn_duration` after it, or the transcript grew in the last `FRESH` seconds.
  Stop-hook continuations ("Are we done now?") and in-place handoffs stay working. So does a turn nobody
  typed, that a background task's end or another session's message started (60082af4-0, 2026-12-27).
  So does a turn that ended while its background agents or tasks run: the pane says "Waiting for 8
  background agents to finish" (1a0b134a-0 read "says done" with 9 agents at work, 2026-12-22).
  With shells only the footer says "5 shells" (2ed6252f-0 waited on its builds, 2026-12-24): `SHELLS_WAIT`,
  unless its last reply hands kuhy work or he said No: then the shell waits for him too (6cf0c979-0 read as
  Working while a shell looked for his phone once a minute, 2026-12-24).
  What runs is what the last Stop hook was told (`at_work`): the footer's "2 background tasks" can be a shell
  and a reminder (2ed6252f-0 listed his steps and read as Working for 38 min, 2026-12-27).
  And a session the context cap ended, until the one that continues it starts (`capped.pending`).
- `permission`: a `permission_prompt` notification came after the last transcript write, and the pane still
  shows the prompt (`term/asking.py`): an allowed command writes nothing until it ends.
- `needs`: the turn ended and its last reply hands kuhy work (`needs.of`; an answer to a Stop hook does not
  hide the reply before it, `lastturn.said`: ed136740-0, 2026-12-28), or his No at a permission prompt
  ended it: Claude stops there and waits for his word (seen on 2.1.358, 2026-12-24). So does an API error.
- `finished`: the turn ended with nothing for him.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from todoimpl.board.needs import DECLINED, FAILED, UNASKED
from todoimpl.tokens_api import paths

from . import asking, capped, lastturn, needs

if TYPE_CHECKING:
    from collections.abc import Callable

FILE = "term.json"
FRESH = 10.0
TEXT = 1500
COMMAND = 4000  # a permission prompt's command: he reads it before he allows it
STARTUP = 30.0  # seconds a fresh session may take to reach its SessionStart hook
# Claude Code's footer while background agents, shells or monitors of the session still run. Not `← N agents`:
# that is the agent switcher, on every pane while any other session runs, idle ones too (kuhy, 2026-12-22,
# 21b9c44a-0: "it thinks this particular session is in progress still").
BACKGROUND = re.compile(
    r"waiting for \d+ background (?:agents?|tasks?)|\b\d+ background tasks?\b", re.IGNORECASE
)
# The same footer when all of them are shells (or monitors): "bypass permissions on · 5 shells · ← 4 agents".
SHELLS = re.compile(r"·\s*\d+ (?:shells?|monitors?)\s*(?:·|$)")
# How long after its last write a session with only shells still counts as at work: a build that ends wakes
# the session, a server it left on never does, and that card must reach him. Of 275 turns a shell woke in the
# 8 days to 2026-12-24, 4 took longer than this.
SHELLS_WAIT = 1200.0
# How long a turn may sit on one command after it asked kuhy for something: then the command waits for him
# (ed136740-0 asked for his PIN and ran `until grep` for the restarts; kuhy, 2026-12-28: "yes").
ASKED_WAIT = 180.0
# What the footer ends with while anything of the session's runs; a tool's own line has it in brackets.
MANAGE = re.compile(r"·\s*↓ to manage")
TIMER = "timer"  # hooks/ti_status.py TIMER: it always wakes the session, a shell may not
PASSIVE = frozenset({"shell", "monitor", TIMER})  # they wait, for him too; any other task is an agent at work
FOOTER = 15  # lines at the pane's end the footer and its agent list fit in
UNSAFE = re.compile(r"[^A-Za-z0-9]")  # Claude Code names a project's dir by its cwd, every other char a dash
PROMPT = "term-prompt.md"  # written just before a fresh session starts: its age is the session's


@dataclass(frozen=True)
class View:
    """One reading of a session."""

    kind: str
    text: str = ""
    session_id: str | None = None
    transcript: str | None = None
    command: str = ""  # permission: what the prompt wants to run
    ask: str = ""  # permission, blocked: that prompt's id, which Allow and Deny send back

    def as_dict(self) -> dict[str, Any]:  # noqa: D102
        return {k: v for k, v in asdict(self).items() if v or k not in {"command", "ask"}}


def read_term(run_dir: Path) -> dict[str, Any]:
    """Return the card's `term.json` (what the status hook saw), {} when it has none.

    When the transcript it names is gone, the newest one of the card's worktree is its session: a test session
    the card's own one started had put itself in the file (`hooks/ti_status.py`, `own`).
    """
    try:
        data = json.loads((run_dir / FILE).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    path = data.get("transcript")
    if isinstance(path, str) and not Path(path).is_file() and (found := _newest(run_dir / "wt")) is not None:
        data.update(session_id=found.stem, transcript=str(found))
    return data


def _newest(cwd: Path) -> Path | None:
    """Return the transcript last written by a session that started in `cwd`, None without one."""
    folder = paths.user_path(".claude/projects") / UNSAFE.sub("-", str(cwd))
    times = {}
    for path in folder.glob("*.jsonl"):
        try:
            times[path] = path.stat().st_mtime
        except OSError:
            continue
    return max(times, key=times.__getitem__, default=None)


def _prompt(term: dict[str, Any], mtime: float, screen: Callable[[], str] | None) -> View | None:
    """Return the permission prompt the session waits at, or None; `mtime` = its last transcript write."""
    note = term.get("notification") or {}
    if note.get("type") != "permission_prompt" or float(note.get("at") or 0) < mtime - 1:
        return None
    sid, path = term.get("session_id"), term.get("transcript")
    pane = screen() if screen is not None else None
    if pane is not None and (ask := asking.read(pane)) is not None:
        command = ask.command if len(ask.command) <= COMMAND else f"{ask.command[:COMMAND]}…"
        return View("permission", ask.reason[:TEXT], sid, path, command, ask.id)
    if pane is None or asking.other(pane):
        return View("permission", str(note.get("message") or "")[:TEXT], sid, path)
    return None


def read(run_dir: Path, *, alive: bool, now: float, screen: Callable[[], str] | None = None) -> View:
    """Return what the card's session does now; `alive` = its tmux pane still runs `claude`.

    `screen` reads the pane; it is called for a session that has had no hook for `STARTUP` seconds, and for a
    turn that ended, whose background agents may still run.
    """
    term = read_term(run_dir)
    sid, path = term.get("session_id"), term.get("transcript")
    if not alive:
        return View("ended", str(term.get("last_message") or "")[-TEXT:], sid, path)
    transcript = Path(path) if isinstance(path, str) else None
    if transcript is None or not transcript.is_file():
        return _unwritten(run_dir, term, now, screen)
    mtime = transcript.stat().st_mtime
    state, reply = lastturn.once(transcript, lastturn.turn)
    if (prompt := _prompt(term, mtime, screen)) is not None:
        return prompt
    if state == "limit":
        return View("limit", reply[:TEXT], sid, path)
    quiet = now - mtime
    if state == "working" and (called := lastturn.once(transcript, lastturn.command_at)):
        asked = needs.of(lastturn.once(transcript, lastturn.said))
        # from the call, not the file: messages that queue up meanwhile write to it too
        if asked and now - max(called, lastturn.last_write(path, main=False)) >= ASKED_WAIT:
            return View("needs", "\n".join(asked)[:TEXT], sid, path)
    if state == "working" or quiet < FRESH:
        return View("working", "", sid, path)
    asked = needs.of(lastturn.once(transcript, lastturn.said))
    asks = state != "settled" or bool(asked)
    if screen is not None and at_work(term.get("background"), screen(), asks=asks, quiet=quiet):
        return View("working", "", sid, path)
    if state == "declined":
        return View("needs", DECLINED, sid, path)
    if capped.pending(sid, now=now):
        return View("working", "", sid, path)
    if screen is not None and now - float(term.get("ended_at") or now) > STARTUP:
        return _blocked(screen(), sid, path)  # a SessionStart would have dropped `ended_at`
    if state == "failed":
        return View("needs", f"{FAILED}{reply}"[:TEXT], sid, path)
    return settled(reply, asked, sid, path)


def _unwritten(run_dir: Path, term: dict[str, Any], now: float, screen: Callable[[], str] | None) -> View:
    """Return the view of a live session with no transcript: just started, never asked, stuck or lost."""
    sid, path = term.get("session_id"), term.get("transcript")
    started = float(term.get("started_at") or now) if term else _started(run_dir, now)
    if screen is None or now - started <= STARTUP:
        return View("working", "", sid, path)  # just started: no SessionStart yet
    pane = screen()
    if term and float(term.get("prompt_at") or 0) >= started:
        return View("lost", shown(pane), sid, path)
    if term and not asking.other(pane):
        return View("needs", UNASKED, sid, path)
    return _blocked(pane, sid, path)


def _blocked(pane: str, sid: str | None, path: str | None) -> View:
    """Return the view of a claude that never started; `ask` names the question the board can answer."""
    ask = asking.shell(pane)
    return View("blocked", shown(pane), sid, path, ask=ask.id if ask is not None else "")


def at_work(tasks: list[str] | None, screen: str, *, asks: bool, quiet: float) -> bool:
    """Say whether a session whose turn ended still works in the background.

    `tasks`: what the last Stop hook said still runs, None when it did not say (then only the pane tells);
    `asks`: the turn waits for kuhy's word; `quiet`: seconds since the transcript's last write. The pane must
    still show a task, as one he stopped wakes nobody. Its "Waiting for 1 background agent to finish" proves
    nothing: the line stays above the next reply once the agent is done.
    """
    waits = not asks and quiet < SHELLS_WAIT
    if tasks is None:
        return background(screen, shells=waits)
    if not any(MANAGE.search(ln) or SHELLS.search(ln) for ln in _tail(screen)):
        return False
    return not PASSIVE.issuperset(tasks) or (bool(tasks) and (waits or (not asks and TIMER in tasks)))


def _tail(screen: str) -> list[str]:
    return [ln for ln in screen.splitlines() if ln.strip()][-FOOTER:]


def background(screen: str, *, shells: bool = True) -> bool:
    """Say whether the pane's footer shows background work; `shells` = running shells alone count as work."""
    tail = _tail(screen)
    return any(BACKGROUND.search(ln) or (shells and SHELLS.search(ln)) for ln in tail)


def _started(run_dir: Path, now: float) -> float:
    try:
        return (run_dir / PROMPT).stat().st_mtime
    except OSError:
        return now  # not a fresh start of the board's: never call it blocked


def shown(screen: str) -> str:
    """Return the pane's text without blank lines and rules, its end when long."""
    lines = [ln.strip() for ln in screen.splitlines()]
    kept = [ln for ln in lines if ln and set(ln) - set("─━-═ ")]
    return "\n".join(kept)[-TEXT:]


def settled(reply: str, asked: list[str], sid: str | None, path: str | None) -> View:
    """Return the view of a turn that ended: needs when it handed kuhy work (`needs.of`), else finished."""
    if asked:
        return View("needs", "\n".join(asked)[:TEXT], sid, path)
    return View("finished", reply[-TEXT:], sid, path)
