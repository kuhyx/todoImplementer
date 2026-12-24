"""What a card's terminal session does now, read from its transcript and `term.json` (DOCS-term.md).

Kinds, the first that fits wins:
- `ended`: the session's `claude` exited (the pane is dead); Send resumes it. One that something killed is
  `cut` instead (`term/revive.py`, added by the watch): it resumes by itself.
- `blocked`: `STARTUP` s after the start no hook has run: Claude Code waits at a dialog of its own (trust,
  login, an API key) that nobody in the pane answers; the text is what the pane shows (7d988c9f-0 sat 5 h
  as Working at "trust this folder?"). So does a session that ended with nothing new in the pane `STARTUP` s
  on: the next `claude` never got to its SessionStart (8c36dae9-0 read "says done" at "Trust this
  repository?", 2026-12-24).
- `lost`: `STARTUP` s after the start its transcript is nowhere, so nothing says what it does; the text is what
  the pane shows (c37edd04-0 read as Working for 9 h, 2026-12-23).
- `limit`: the turn stopped on the plan limit; his `autoContinueAtUsageLimit` resumes it.
- `working`: a prompt has no `turn_duration` after it, or the transcript grew in the last `FRESH` seconds.
  Stop-hook continuations ("Are we done now?") and in-place handoffs stay working.
  So does a turn that ended while its background agents or tasks run: the pane says "Waiting for 8
  background agents to finish" (1a0b134a-0 read "says done" with 9 agents at work, 2026-12-22).
  With shells only the footer says "5 shells" (2ed6252f-0 waited on its builds, 2026-12-24): `SHELLS_WAIT`.
  And a session the context cap ended, until the one that continues it starts (`capped.pending`).
- `permission`: a `permission_prompt` notification came after the last transcript write, and the pane still shows
  the prompt (`term/asking.py`): an allowed command writes nothing until it ends.
- `needs`: the turn ended and its last reply hands kuhy work (`needs.lines`).
- `finished`: the turn ended with nothing for him.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from todoimpl.tokens_api import paths

from . import asking, capped, needs

if TYPE_CHECKING:
    from collections.abc import Callable

FILE = "term.json"
FRESH = 10.0
TAIL = 4 << 20  # bytes of the transcript read back from its end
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
# the session, a server it left on never does, and that card must reach him.
SHELLS_WAIT = 3600.0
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
    ask: str = ""  # permission: that prompt's id, which Allow and Deny send back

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


def _records(path: Path) -> list[dict[str, Any]]:
    """Return the transcript's last records, newest first."""
    with path.open("rb") as handle:
        size = path.stat().st_size
        handle.seek(max(0, size - TAIL))
        raw = handle.read().split(b"\n")
    if size > TAIL:
        raw = raw[1:]  # the first line was cut
    out: list[dict[str, Any]] = []
    for line in reversed(raw):
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


# What a transcript's tail said, by path, for as long as the file is the same (mtime_ns, size): the watch
# asks every 3 s per card, and most sessions rest. Only the verdict is kept, never the parsed records.
_READ: dict[tuple[str, Path], tuple[tuple[int, int], Any]] = {}
READ_MAX = 512


def _once[T](path: Path, fold: Callable[[list[dict[str, Any]]], T]) -> T:
    """Return `fold(_records(path))`, computed once per version of the file."""
    st = path.stat()  # before the read: a write in between is read again next time
    sig, key = (st.st_mtime_ns, st.st_size), (fold.__name__, path)
    hit = _READ.get(key)
    if hit is None or hit[0] != sig:
        if len(_READ) >= READ_MAX:
            _READ.clear()
        hit = _READ[key] = (sig, fold(_records(path)))
    found: T = hit[1]
    return found


def _text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            str(b.get("text", "")) for b in content if isinstance(b, dict) and b.get("type") == "text"
        )
    return ""


def _prompt(rec: dict[str, Any]) -> bool:
    """Say whether a record is a typed prompt: user text, not meta, a tool result or a command."""
    if rec.get("type") != "user" or rec.get("isMeta") or rec.get("isSidechain"):
        return False
    content = (rec.get("message") or {}).get("content")
    if isinstance(content, list) and any(
        isinstance(b, dict) and b.get("type") == "tool_result" for b in content
    ):
        return False
    text = _text(content).lstrip()
    return bool(text) and not text.startswith(("<command-", "<local-command", "<task-notification"))


def _turn(records: list[dict[str, Any]]) -> tuple[str, str]:
    """Return (state, last reply) of the newest turn: state is working, settled or limit.

    A limit with a model reply after it is over: the reset's auto-continue is a meta prompt, not a typed one,
    so the walk would reach the old `rate_limit` record (1a0b134a-0 read "plan limit" for hours, working).
    """
    reply, answered, chat = "", False, False
    for rec in records:
        kind = rec.get("type")
        if kind == "system" and (rec.get("subtype") == "turn_duration" or (not chat and _sdk_end(rec))):
            return "settled", reply or _last_reply(records)
        chat = chat or kind in {"user", "assistant"}
        if kind == "assistant" and not rec.get("isSidechain"):
            text = _text((rec.get("message") or {}).get("content"))
            if rec.get("isApiErrorMessage") and rec.get("error") == "rate_limit":
                return ("working", reply) if answered else ("limit", text)
            answered = answered or not rec.get("isApiErrorMessage")
            reply = reply or text
        if _prompt(rec):
            return "working", reply
    return "working", reply


def _sdk_end(rec: dict[str, Any]) -> bool:
    """Say whether a record ends a turn of an Agent SDK session (`term/creditrepl.py`, on the free credits).

    The SDK's CLI writes no `turn_duration`; its turn ends at the Stop hooks' summary when no hook sent Claude
    on (`hookErrors`: "Are we done now?"), and only when no chat record came after it.
    """
    sdk = str(rec.get("entrypoint") or "").startswith("sdk")
    return sdk and rec.get("subtype") == "stop_hook_summary" and not rec.get("hookErrors")


def _last_reply(records: list[dict[str, Any]]) -> str:
    for rec in records:
        main = (
            rec.get("type") == "assistant" and not rec.get("isSidechain") and not rec.get("isApiErrorMessage")
        )
        if main and (text := _text((rec.get("message") or {}).get("content")).strip()):
            return text
    return ""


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
        started = float(term.get("started_at") or now) if term else _started(run_dir, now)
        if screen is not None and now - started > STARTUP:
            return View("lost" if term else "blocked", shown(screen()), sid, path)
        return View("working", "", sid, path)  # just started: no SessionStart yet
    mtime = transcript.stat().st_mtime
    state, reply = _once(transcript, _turn)
    note = term.get("notification") or {}
    if note.get("type") == "permission_prompt" and float(note.get("at") or 0) >= mtime - 1:
        pane = screen() if screen is not None else None
        if pane is not None and (ask := asking.read(pane)) is not None:
            return View("permission", ask.reason[:TEXT], sid, path, ask.command if len(ask.command) <= COMMAND else f"{ask.command[:COMMAND]}…", ask.id)
        if pane is None or asking.other(pane):
            return View("permission", str(note.get("message") or "")[:TEXT], sid, path)
    if state == "limit":
        return View("limit", reply[:TEXT], sid, path)
    quiet = now - mtime
    if state == "working" or quiet < FRESH or (screen is not None and background(screen(), quiet)):
        return View("working", "", sid, path)
    if capped.pending(sid, now=now):
        return View("working", "", sid, path)
    if screen is not None and now - float(term.get("ended_at") or now) > STARTUP:
        return View("blocked", shown(screen()), sid, path)  # a SessionStart would have dropped `ended_at`
    return settled(reply, sid, path)


def background(screen: str, quiet: float = 0.0) -> bool:
    """Say whether the pane's footer shows background work; `quiet` = seconds since the session last wrote."""
    tail = [ln for ln in screen.splitlines() if ln.strip()][-FOOTER:]
    return any(BACKGROUND.search(ln) or (quiet < SHELLS_WAIT and SHELLS.search(ln)) for ln in tail)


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


def settled(reply: str, sid: str | None, path: str | None) -> View:
    """Return the view of a turn that ended: needs when its reply hands kuhy work, else finished."""
    found = needs.lines(reply)
    if found:
        return View("needs", "\n".join(found)[:TEXT], sid, path)
    return View("finished", reply[-TEXT:], sid, path)


def last_reply(transcript: str | None, limit: int = 6000) -> str:
    """Return the session's last reply in full (its end when longer than `limit`), "" when none reads."""
    path = Path(transcript) if isinstance(transcript, str) else None
    try:
        reply = _once(path, _last_reply) if path is not None and path.is_file() else ""
    except OSError:
        return ""
    return reply[-limit:]


def open_turn(transcript: str | None) -> bool:
    """Say whether the transcript ends inside a turn: no end came after the last prompt."""
    path = Path(transcript) if isinstance(transcript, str) else None
    try:
        return path is not None and path.is_file() and _once(path, _turn)[0] == "working"
    except OSError:
        return False


def last_write(transcript: str | None) -> float:
    """Return when the session or one of its subagents last wrote (epoch), 0 when nothing reads.

    A background agent writes only its own `<session>/subagents/*.jsonl`: the main transcript stays still
    while it works (52aa4dbd-0 read as finished while its agent fixed the board, 2026-12-14).
    """
    if not isinstance(transcript, str):
        return 0.0
    path = Path(transcript)
    files = [path, *path.with_suffix("").joinpath("subagents").glob("*.jsonl")]
    times = []
    for found in files:
        try:
            times.append(found.stat().st_mtime)
        except OSError:
            continue
    return max(times, default=0.0)
