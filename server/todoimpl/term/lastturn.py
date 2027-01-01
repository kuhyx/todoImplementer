"""How the last turn in a session's transcript stands: open, ended, stopped by his No or an error, or at the plan limit.

`term/status.py` folds it into a card's view; `revive` and `autopilot` ask it by the transcript's path.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

TAIL = 4 << 20  # bytes of the transcript read back from its end
INTERRUPTED = "[Request interrupted by user for tool use]"
NOTICE = "<task-notification"  # a background task that ended: Claude Code prompts the session with it
FEEDBACK = re.compile(r"\A(?:Stop hook feedback|<task-notification>\s*<summary>Stop hook feedback</summary>)")
# The Stop hooks of ~/.claude/hooks that only ask how it stands: Claude answers them, not kuhy, and one says "no
# further summary than your last reply". Any other sends it back to work or to write the reply again.
STANDS = ("Are we done now?", "Waiting detected")
REWRITES = ("gives kuhy manual steps", "Yes, do it now", "yes commit and push")  # may come in the same feedback
SENT = re.compile(r"\s*(?:<(?!pasted_content)|\[Cross-session)")  # a queued message that he did not type
REFUSED = "UserPromptSubmit operation blocked by hook"  # the context cap refuses a prompt: no turn starts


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


def once[T](path: Path, fold: Callable[[list[dict[str, Any]]], T]) -> T:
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
    return bool(typed(rec))


def typed(rec: dict[str, Any]) -> str:
    """Return the text of a typed prompt, "" for any other record."""
    if rec.get("type") != "user" or rec.get("isMeta") or rec.get("isSidechain"):
        return ""
    content = (rec.get("message") or {}).get("content")
    if isinstance(content, list) and any(
        isinstance(b, dict) and b.get("type") == "tool_result" for b in content
    ):
        return ""
    text = _text(content).lstrip()
    return "" if text.startswith(("<command-", "<local-command", NOTICE)) else text


def _woken(rec: dict[str, Any]) -> bool:
    """Say whether a record starts a turn nobody typed: a background task's end, or another session's message."""
    if rec.get("type") != "user" or rec.get("isSidechain"):
        return False
    if (rec.get("origin") or {}).get("kind") not in {None, "human"}:
        return True
    return _text((rec.get("message") or {}).get("content")).lstrip().startswith(NOTICE)


def _mid_turn(rec: dict[str, Any]) -> bool:
    """Say whether kuhy typed this while a turn ran: it still queues, or the turn took it in."""
    taken = rec.get("attachment") or {}
    if taken.get("type") == "queued_command":
        return (taken.get("origin") or {}).get("kind") == "human"
    return rec.get("operation") == "enqueue" and not SENT.match(str(rec.get("content") or "<"))


def turn(records: list[dict[str, Any]]) -> tuple[str, str]:
    """Return (state, last reply) of the newest turn: state is working, settled, declined, failed or limit.

    A limit with a model reply after it is over: the reset's auto-continue is a meta prompt, not a typed one,
    so the walk would reach the old `rate_limit` record (1a0b134a-0 read "plan limit" for hours, working).
    An end with a model reply or a `_woken` prompt after it is an older turn's: a build that ended had woken
    60082af4-0, and it read "says done" through each command of 10 s or more (kuhy, 2026-12-27).
    An API error ends its turn with no `turn_duration` and no Stop hook: with no chat record after it the turn is
    `failed` (6cf0c979-0 read Working for 5 h on a 400, and Done was off; 2026-12-29).
    """
    reply, answered, chat, woken, refused = "", False, False, False, False
    for at, rec in enumerate(records):
        kind = rec.get("type")
        if kind == "system" and (rec.get("subtype") == "turn_duration" or (not chat and _sdk_end(rec))):
            if answered or woken:
                return "working", reply
            return "settled", reply or _last_reply(records)
        refused = refused or (kind == "system" and str(rec.get("content") or "").startswith(REFUSED))
        woken = woken or (not refused and _woken(rec))
        later, chat = chat, chat or kind in {"user", "assistant"}
        if kind == "assistant" and not rec.get("isSidechain"):
            text = _text((rec.get("message") or {}).get("content"))
            if rec.get("isApiErrorMessage") and rec.get("error") == "rate_limit":
                return ("working", reply) if answered else ("limit", text)
            if rec.get("isApiErrorMessage") and not later:
                return "failed", text
            answered = answered or not rec.get("isApiErrorMessage")
            reply = reply or text
        if _prompt(rec):
            return "declined" if _declined(records[at:]) else "working", reply
    return "working", reply


def _declined(records: list[dict[str, Any]]) -> bool:
    """Say whether a turn's newest record is the stop that No at a permission prompt makes; no `turn_duration` follows it.

    Escape and the day's cap (`autopilot`) write the same line without a `declined-call`: theirs is the overseer's.
    """
    if not _text((records[0].get("message") or {}).get("content")).startswith(INTERRUPTED):
        return False
    call = next((rec["type"] for rec in records if rec.get("type") in {"declined-call", "assistant"}), "")
    return bool(call == "declined-call")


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


def said(records: list[dict[str, Any]]) -> list[str]:
    """Return what the session last told kuhy, newest first: its last reply, and each one a Stop hook asked about.

    ed136740-0 asked for his PIN, "Are we done now?" got "the job starts when he unlocks it", and the card read
    that alone: Working (kuhy, 2026-12-28, "it is acutlaly waiting for me"). Of 2,137 turn ends in the week to
    that day, 48 cards at rest hid what he was asked so.
    """
    out: list[str] = []
    reply = ""
    for rec in records:
        text = _text((rec.get("message") or {}).get("content")).strip()
        if rec.get("type") == "assistant" and not rec.get("isSidechain") and not rec.get("isApiErrorMessage"):
            reply = reply or text
            continue
        fed = rec.get("type") == "user" and not rec.get("isSidechain") and FEEDBACK.match(text) is not None
        his = not fed and (_prompt(rec) or _mid_turn(rec))
        if not (fed or his or _woken(rec)):
            continue
        out += [reply] if reply else []
        reply = ""
        stands = fed and any(h in text for h in STANDS) and not any(h in text for h in REWRITES)
        if (out and not stands) or his:  # his own word settles what he was asked before
            return out
    return [*out, reply] if reply else out


def command_at(records: list[dict[str, Any]]) -> float:
    """Return when the Bash command the session sits on was called (epoch), 0 when it sits on none."""
    for rec in records:
        if rec.get("type") in {"user", "assistant"} and not rec.get("isSidechain"):
            content = (rec.get("message") or {}).get("content")
            blocks = content if rec["type"] == "assistant" and isinstance(content, list) else []
            bash = any(b.get("name") == "Bash" for b in blocks if isinstance(b, dict))
            at = rec.get("timestamp") if bash else None
            return datetime.fromisoformat(at).timestamp() if at else 0.0
    return 0.0


def last_reply(transcript: str | None, limit: int = 6000) -> str:
    """Return the session's last reply in full (its end when longer than `limit`), "" when none reads."""
    path = Path(transcript) if isinstance(transcript, str) else None
    try:
        reply = once(path, _last_reply) if path is not None and path.is_file() else ""
    except OSError:
        return ""
    return reply[-limit:]


def open_turn(transcript: str | None) -> bool:
    """Say whether the transcript ends inside a turn: no end came after the last prompt, or an API error cut it."""
    return _state(transcript) in {"working", "failed"}


def declined(transcript: str | None) -> bool:
    """Say whether the last turn stopped at his No to a command: Claude waits for his word, whatever restarts it."""
    return _state(transcript) == "declined"


def _state(transcript: str | None) -> str:
    path = Path(transcript) if isinstance(transcript, str) else None
    try:
        return once(path, turn)[0] if path is not None and path.is_file() else ""
    except OSError:
        return ""


def last_write(transcript: str | None, *, main: bool = True) -> float:
    """Return when the session (unless not `main`) or a subagent of it last wrote (epoch), 0 when nothing reads.

    A background agent writes only its own `<session>/subagents/*.jsonl`: the main transcript stays still
    while it works (52aa4dbd-0 read as finished while its agent fixed the board, 2026-12-14).
    """
    if not isinstance(transcript, str):
        return 0.0
    path = Path(transcript)
    files = [*([path] if main else []), *path.with_suffix("").joinpath("subagents").glob("*.jsonl")]
    times = []
    for found in files:
        try:
            times.append(found.stat().st_mtime)
        except OSError:
            continue
    return max(times, default=0.0)
