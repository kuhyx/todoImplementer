"""How the last turn in a session's transcript stands: open, ended, stopped by his No, or at the plan limit.

`term/status.py` folds it into a card's view; `revive` and `autopilot` ask it by the transcript's path.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

TAIL = 4 << 20  # bytes of the transcript read back from its end
INTERRUPTED = "[Request interrupted by user for tool use]"
NOTICE = "<task-notification"  # a background task that ended: Claude Code prompts the session with it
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
    if rec.get("type") != "user" or rec.get("isMeta") or rec.get("isSidechain"):
        return False
    content = (rec.get("message") or {}).get("content")
    if isinstance(content, list) and any(
        isinstance(b, dict) and b.get("type") == "tool_result" for b in content
    ):
        return False
    text = _text(content).lstrip()
    return bool(text) and not text.startswith(("<command-", "<local-command", NOTICE))


def _woken(rec: dict[str, Any]) -> bool:
    """Say whether a record starts a turn nobody typed: a background task's end, or another session's message."""
    if rec.get("type") != "user" or rec.get("isSidechain"):
        return False
    if (rec.get("origin") or {}).get("kind") not in {None, "human"}:
        return True
    return _text((rec.get("message") or {}).get("content")).lstrip().startswith(NOTICE)


def turn(records: list[dict[str, Any]]) -> tuple[str, str]:
    """Return (state, last reply) of the newest turn: state is working, settled, declined or limit.

    A limit with a model reply after it is over: the reset's auto-continue is a meta prompt, not a typed one,
    so the walk would reach the old `rate_limit` record (1a0b134a-0 read "plan limit" for hours, working).
    An end with a model reply or a `_woken` prompt after it is an older turn's: a build that ended had woken
    60082af4-0, and it read "says done" through each command of 10 s or more (kuhy, 2026-12-27).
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
        chat = chat or kind in {"user", "assistant"}
        if kind == "assistant" and not rec.get("isSidechain"):
            text = _text((rec.get("message") or {}).get("content"))
            if rec.get("isApiErrorMessage") and rec.get("error") == "rate_limit":
                return ("working", reply) if answered else ("limit", text)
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


def last_reply(transcript: str | None, limit: int = 6000) -> str:
    """Return the session's last reply in full (its end when longer than `limit`), "" when none reads."""
    path = Path(transcript) if isinstance(transcript, str) else None
    try:
        reply = once(path, _last_reply) if path is not None and path.is_file() else ""
    except OSError:
        return ""
    return reply[-limit:]


def open_turn(transcript: str | None) -> bool:
    """Say whether the transcript ends inside a turn: no end came after the last prompt."""
    return _state(transcript) == "working"


def declined(transcript: str | None) -> bool:
    """Say whether the last turn stopped at his No to a command: Claude waits for his word, whatever restarts it."""
    return _state(transcript) == "declined"


def _state(transcript: str | None) -> str:
    path = Path(transcript) if isinstance(transcript, str) else None
    try:
        return once(path, turn)[0] if path is not None and path.is_file() else ""
    except OSError:
        return ""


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
