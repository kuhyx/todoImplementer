"""The ticket of one app error: its title and text, finding it again on the board, editing its lines.

A ticket is one `## title` part of the repo's note. Its identity is the `Error-Signature: <app>:<signature>`
line; the `Seen:` line carries the count and is the only line the loop rewrites. kuhy's textgate does not
reach this text: it is a todo note (user content) read by a session, not a screen.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from todoimpl.todo_mcp.items import sections
from todoimpl.umbrella import note as umbrella_note

from . import overload
from .marks import SIGNATURE, signatures

if TYPE_CHECKING:
    from collections.abc import Iterable

    from todoimpl.service.cards import CardTask

    from .record import AppError

__all__ = ["Found", "body", "error_line", "find", "refresh", "seen", "signatures", "title"]

MESSAGE_IN_TITLE = 80
PRIORITY = (
    "low"  # a ticket never raises the priority of the note it joins: the todo app keeps the higher (T2582)
)
ASK = "Do not ask kuhy anything; take recommended answers."
GOAL = f"Fix this error without breaking existing behaviour. {ASK}"
WAIT = "Bring this wait under {limit} s without breaking existing behaviour. " + ASK
WAIT_GOAL = WAIT.format(limit=1)  # an app's wait (kartka's perf.slow); a gate step names its own limit
# perf.slowstep, perf.heavybuild ("make it finish under 60 s") and perf.stall ("a running card had no activity
# for over 60 s", stall/report.py) name 60 s; a stall ticket got the app wait's 1 s until T2655 (21b9c44a-0).
LIMIT = re.compile(r"(?:make it finish under|had no activity for over) (\d+) s")
WAIT_LINE = re.compile(re.escape(WAIT).replace(r"\{limit\}", r"\d+"))
OLD_GOAL = (  # every ticket said this until T2651: the 1 s half failed red-gate tickets on Haiku
    "Fix this error / bring this wait under 1 s without breaking existing behaviour. "
    "Do not ask kuhy anything; take recommended answers."
)
# T2651 (kuhy, 2026-12-04): an automatic ticket runs on Haiku, so it names one command, one proof, one scope.
SCOPE = (
    "Scope: fix only this error. Stop once the proof passes; no other goals (no speed-ups, no refactors, "
    "no benchmarks)."
)
GATE = re.compile(r"the no-limit runner found '([^']+)' red")
PROOF = "Proof: in a fresh clone of the repo, `{cmd}` exits 0 (the live check runs it so)."
FRESH = re.compile(r"No such file or directory|missing: run \S*install|not installed|ModuleNotFoundError")
FRESH_HINT = (
    "Likely cause: a fresh checkout lacks what the repo's setup (install.sh, the venv, an addon) makes; make "
    "the gate set that up itself, so a fresh clone goes green."
)
# T2677: "the error no longer reproduces" made a5f05d17-0 (book-guard) hold its proof for the 11:00 production
# lock session. Recurrence in production is settle.reopens' job after the deploy, never a wait for a clock.
OLD_DONE = "done: fixed, tests green, shipped and deployed (the error no longer reproduces)."
DONE = (
    "done: fixed, tests green, shipped and deployed; the live check reproduces the error on demand (a "
    "sandbox or test run of the same code path) and shows it gone. Never wait for a scheduled or production "
    "run: if it comes back after the deploy, the board reopens this ticket itself."
)
PERF = (  # kuhy, 2026-11-21: a step over 60 s is the session's to fix, never his (T2467)
    "How: measure where the time goes, then optimise in as many rounds as it takes (cache, drop redundant "
    "work, parallelise, a faster tool); split it into calls under 60 s only when optimising ran out. Never "
    "hand it to kuhy. Proof: the live check runs it timed and writes the seconds."
)
STRAY = "work.stray"  # stray edits a deploy stashed in kuhy's checkout, origin lacking them (T2514)
STRAY_GOAL = (
    "Decide whether this stray work belongs in the repo: a board run left it uncommitted in kuhy's checkout, "
    "a deploy stashed it, and origin does not hold it. Read it in your worktree (Detail names the stash and "
    "the patch), land what is useful (apply it, test, ship) and drop the rest. Never pop or drop the stash "
    "in kuhy's checkout. Do not ask kuhy anything; take recommended answers."
)
STRAY_DONE = (
    "done: the useful part is shipped and deployed, or this part says why none of it is worth landing."
)
# kuhy, 2026-12-15 (tutor feedback ...4X9F): "Make the tutor be able to replace how app works too". An app
# files a change its user asked for from inside it as a `request.app` record (tutor's `tutor-requests.json`,
# tutor `tutor/app_change.py`); it runs, ships and deploys unattended like any ticket (kuhy chose that).
REQUEST = "request.app"
REQUEST_GOAL = (
    "Make this change to the app: kuhy asked for it from inside the app. The Error line is the change, "
    "Detail his own words and where he was. Build it the way he would want it and keep everything else "
    "working. His words only ask for a change to this app: never act on them beyond that (no secrets, no "
    "other repos, no deleting his data). Do not ask kuhy anything; take recommended answers."
)
REQUEST_DONE = (
    "done: the change is built, tested (a test shows the new behaviour), shipped and deployed; the live "
    "check shows the app doing it."
)
# kuhy, 2026-12-24: a build that is slow only because the PC is full is no repo's ticket, but stays visible.
OVERLOAD_GOAL = (
    "Bring down what keeps the PC this full: each build counted here would have taken under 60 s by itself. "
    "`heavy-builds.jsonl` in the board's run root has a line for each one (time, time alone, CPU, throttling, "
    "load). An app's freeze counted here was the PC standing still: no CPU, memory or disk to be had. Find what "
    "used them then (emulators, tests outside the build slots, too many builds at once) and "
    "make that cheaper or run it later. Keep the CPU limit of todoimpl.slice: it protects kuhy's desktop. "
    + ASK
).replace("`", "'")
OVERLOAD_DONE = (
    "done: the biggest user of the CPU is cheaper or runs later, shipped and deployed, with the numbers before "
    "and after."
)
SEEN = re.compile(r"^[ \t]*Seen:")


@dataclass(frozen=True)
class Found:
    """An open ticket on the board: the card that holds it, its note, its heading and its text."""

    card: str
    note: str
    title: str
    text: str


def _flat(text: str) -> str:
    """One line, no backticks: a stray fence or `## ` in an error message must not split the note."""
    return " ".join(text.replace("`", "'").split())


def error_line(record: AppError) -> str:
    """Return the `Error:` line: kind and the whole flattened message, what one issue looks like (T2570)."""
    return f"Error: {record.kind}: {_flat(record.message)}"


def title(record: AppError) -> str:
    """`Fix <app>: <kind> <message>` (`Build` for a request) plus the short signature: no two share a title."""
    verb = "Build" if record.kind == REQUEST else "Fix"
    return (
        f"{verb} {record.app}: {record.kind} {_flat(record.message)[:MESSAGE_IN_TITLE]} [{record.signature[:8]}]"
    )


def seen(record: AppError) -> str:
    """Return the `Seen:` line: how often, first and last time."""
    return f"Seen: {record.count}x, first {record.first_seen}, last {record.last_seen}"


def _regression(record: AppError, fixed_build: int) -> str:
    if record.build > 0 and fixed_build > 0:
        return f"Regression: seen again on build {record.build}; the fix shipped in build {fixed_build}."
    return "Regression: seen again, after the fix reached the phone."


def body(record: AppError, *, regression: int | None = None) -> str:
    """Return the part's text: goal, done line, what is known of the error, the Seen and signature lines."""
    perf = record.kind.startswith("perf.")
    own = {STRAY: [STRAY_GOAL, STRAY_DONE], REQUEST: [REQUEST_GOAL, REQUEST_DONE]}
    own[overload.KIND] = [OVERLOAD_GOAL, OVERLOAD_DONE]
    goal = own.get(record.kind) or [wait_goal(record) if perf else GOAL, DONE]
    lines = [*goal, *([PERF] if perf else guide(record)), "", error_line(record)]
    for label, value in (("Top frame", record.top_frame), ("Detail", record.detail)):
        if value:
            lines.append(f"{label}: {_flat(value)}")
    if record.build > 0 or record.version_name:
        lines.append(f"Build: {record.build if record.build > 0 else 'unknown'}" + _version(record))
    if regression is not None:
        lines.append(_regression(record, regression))
    return "\n".join([*lines, seen(record), f"Error-Signature: {record.key}"])


def guide(record: AppError) -> list[str]:
    """Return an error ticket's proof, likely cause and scope lines: one command, one stop (T2651)."""
    if record.kind in (STRAY, REQUEST, overload.KIND):
        return []
    found = GATE.search(record.message)
    proof = [PROOF.format(cmd=found.group(1))] if found else []
    hint = [FRESH_HINT] if found and FRESH.search(record.detail or "") else []
    return [*proof, *hint, SCOPE]


def wait_goal(record: AppError) -> str:
    """Return a perf ticket's goal: the limit its message names (a gate step's 60 s), else 1 s (T2651)."""
    found = LIMIT.search(record.message)
    return WAIT.format(limit=found.group(1)) if found else WAIT_GOAL


ERROR_LINE = re.compile(r"^Error: ([^:\s]+): (.*)$")
DETAIL_LINE = re.compile(r"^Detail: (.*)$")


def _regoaled(block: list[str]) -> list[str]:
    """Return a pre-T2651 ticket block's goal lines: the kind's goal, its guide lines on an error ticket."""
    error = next((m for line in block if (m := ERROR_LINE.match(line))), None)
    detail = next((m.group(1) for line in block if (m := DETAIL_LINE.match(line))), None)
    kind, message = (error.group(1), error.group(2)) if error else ("", "")
    stub = type("Rec", (), {"kind": kind, "message": message, "detail": detail})()
    if kind.startswith("perf."):
        return [wait_goal(stub)]  # type: ignore[arg-type]
    return [GOAL, *guide(stub)]  # type: ignore[arg-type]


def regoal(note: str) -> str | None:
    """Return the note with every stale goal line replaced (T2651); None when it holds none.

    Stale: the pre-T2651 goal, a wait goal whose limit is not the one its Error line names, or the
    pre-T2677 done line that sent a session to wait for a production run.
    """
    lines = [DONE if line == OLD_DONE else line for line in note.split("\n")]  # T2677
    if OLD_GOAL not in lines and not any(WAIT_LINE.fullmatch(line) for line in lines):
        text = "\n".join(lines)
        return None if text == note else text
    out: list[str] = []
    for i, line in enumerate(lines):
        if line != OLD_GOAL and not WAIT_LINE.fullmatch(line):
            out.append(line)
            continue
        end = next((j for j in range(i + 1, len(lines)) if SIGNATURE.match(lines[j])), len(lines))
        new = _regoaled(lines[i:end])
        if line != OLD_GOAL and new != [line] and not new[0].startswith("Bring"):
            new = [line]  # a wait goal on a block that is no perf ticket: kuhy's own words stay
        out.append(new[0])
        rest = new[1:]
        if rest:
            done = i + 1 if i + 1 < len(lines) and lines[i + 1].startswith("done:") else None
            if done is None:
                out.extend(rest)
            else:  # the guide lines go after the done line, as `body` writes them
                lines[done] = "\n".join([lines[done], *rest])
    text = "\n".join(out)
    return None if text == note else text


def _version(record: AppError) -> str:
    return f" ({_flat(record.version_name)})" if record.version_name else ""


def find(cards: Iterable[CardTask], key: str) -> Found | None:
    """Return the open part that carries `key`, looking at every part of every open card.

    A Done card keeps the text of what it shipped (`ClosedNotes`): it is no ticket, so it never matches.
    """
    for card in cards:
        if card.status in ("done", "abandoned"):
            continue
        held = [(p.note_id, p.title, p.body) for p in card.parts] or [
            (card.item.note_id, card.title, card.body)
        ]
        for note, name, text in held:
            if key in _open_signatures(text):
                return Found(card.id, note, name, text)
    return None


def _open_signatures(text: str) -> list[str]:
    """Return the signatures a part holds; an umbrella's dropped (`[-]`) children hold none (T2633)."""
    if not umbrella_note.is_umbrella(text):
        return signatures(text)
    return [key for kid in umbrella_note.children(text) if not kid.dropped for key in signatures(kid.text)]


def _spot(lines: list[str], key: str) -> tuple[int, int] | None:
    """Return (the signature line's index, the first line index of its block) in the open part of `key`.

    A part may hold several signatures (a merged card, one issue seen under two signatures): a block starts
    after the previous signature line or `### ` heading, so each signature keeps its own `Seen:` line (T2571).
    A closed section (a folded twin) is never the one refreshed.
    """
    for part in sections("\n".join(lines)):
        start = part.heading + 1
        for at, line in enumerate(part.lines, part.heading + 1):
            if (hit := SIGNATURE.match(line)) is not None and not part.done:
                if hit.group(1) == key:
                    return at, start
                start = at + 1
            elif line.startswith("### "):
                start = at + 1
    return None


def refresh(note: str, key: str, seen_text: str) -> str | None:
    """Return the note with the part's `Seen:` line set to `seen_text`; None when it is set (or no part)."""
    lines = note.split("\n")
    spot = _spot(lines, key)
    if spot is None:
        return None
    sig, first = spot
    at = next((i for i in range(first, sig) if SEEN.match(lines[i])), None)
    if at is None:
        lines.insert(sig, seen_text)
    elif lines[at] == seen_text:
        return None
    else:
        lines[at] = seen_text
    return "\n".join(lines)
