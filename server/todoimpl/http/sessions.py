"""GET /api/sessions[/state|/<id>/transcript] and POST /api/sessions/<verb> (contracts/sessions.schema.json).

Verbs: resume, mark, delete, handoff, and send, new, stop (a phone or page turn in a session, sessions/phoneturn.py;
their bodies are checked against `send_body`, `new_body` and `stop_body` exactly, a bad one is a 400), and answer
(`answer_body`: kuhy's Allow or Deny at the prompt a session waits at; kuhy, 2026-12-29: "yes").

The POSTs run after the same Origin + CSRF check as Ship (`Router.post`): this server is reachable through
Caddy and Google sign-in, and a resume opens a terminal on the desktop. Mutation outcomes, refusals
included, are HTTP 200 with the `result` shape; only bad JSON is a 400. A handoff creates the task through
the board's new-task service and presses the card's Start the way POST /api/new-task does.
"""

from __future__ import annotations

import json
import logging
import re
import time
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable
from urllib.parse import parse_qs

from todoimpl import modelpick
from todoimpl.newtask import noteimages
from todoimpl.sessions import api, phonestore, phoneturn, remote, router, termsession, transcript
from todoimpl.sessions.handoff import NOT_STARTED, STARTED
from todoimpl.sessions.result import to_payload

from .reply import Reply, error_reply, json_reply

if TYPE_CHECKING:
    from todoimpl.sessions.commands import CommandRunner
    from todoimpl.sessions.handoff import Board

    from .backend import Backend
    from .newtask import NewTask

GET_PATH = "/api/sessions"
STATE_PATH = "/api/sessions/state"
POST_PATH = re.compile(r"/api/sessions/(resume|mark|delete|handoff|send|new|stop|term|open|end|answer)")
TRANSCRIPT_PATH = re.compile(r"/api/sessions/([^/]+)/transcript")
TURN_VERBS = frozenset({"send", "new", "stop"})
TERM_VERBS = frozenset({"term", "open", "end", "answer"})  # the board's session cards (sessions/termsession.py)
MAX_TEXT = 100_000
MAX_IMAGES = 20
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
OFFSET = re.compile(r"[0-9]{1,15}")
log = logging.getLogger("todoimpl.http")


class Host(Protocol):
    """What the routes need from the Router: its command runner, the backend and the card's Start click."""

    sessions_runner: CommandRunner
    backend: Backend

    def start_card(self, card: str) -> Reply:
        """Press Start on `card` exactly as the page does."""
        ...


@runtime_checkable
class TaskMaker(Protocol):
    """The part of `NewTaskService` a handoff drives."""

    def adopt(self, task: NewTask, key: str) -> tuple[str, str] | None:
        """Return (note id8, card) of the task's own open section (its key in the body), else None."""
        ...

    def add(self, task: NewTask) -> str:
        """Add the task; return its note id8."""
        ...

    def card_of(self, note8: str, task: NewTask) -> str | None:
        """Return the card holding the section, None when it never shows."""
        ...


class _Board:
    """`handoff.Board` over the backend's new-task service and the Router's Start."""

    def __init__(self, tasks: TaskMaker, host: Host) -> None:
        self._tasks = tasks
        self._host = host

    def adopt(self, task: NewTask, key: str) -> tuple[str, str] | None:
        return self._tasks.adopt(task, key)

    def add(self, task: NewTask) -> str:
        return self._tasks.add(task)

    def card_of(self, note8: str, task: NewTask) -> str | None:
        return self._tasks.card_of(note8, task)

    def start(self, card: str) -> str:
        # As POST /api/new-task (`_guard` around Start): the task exists now, so a Start that breaks only
        # leaves the card waiting; it must not turn the handoff into a 500 that leaves the session unmarked.
        # A card whose terminal session runs takes the new part into it (term/parts.py).
        try:
            return STARTED if self._pressed(card) else NOT_STARTED
        except Exception:
            log.exception("handoff: Start of %s failed", card)
            return NOT_STARTED

    def _pressed(self, card: str) -> bool:
        return self._host.start_card(card).status == HTTPStatus.OK


def _board(host: Host) -> Board | None:
    tasks = getattr(host.backend, "new_task_service", None)
    return _Board(tasks, host) if isinstance(tasks, TaskMaker) else None


def listing(host: Host) -> Reply:
    """Serve the scanned list of manual sessions."""
    return json_reply(api.listing(host.sessions_runner))


def state(host: Host) -> Reply:
    """Serve what each open manual session left running outside it (jobs, units, CI runs, unfixed errors)."""
    return json_reply(api.state_listing(host.sessions_runner))


def _text(body: dict[str, Any]) -> str | None:
    text = body.get("text")
    ok = isinstance(text, str) and 1 <= len(text) <= MAX_TEXT
    return None if ok else f"text must be 1..{MAX_TEXT} characters"


def _images(body: dict[str, Any]) -> tuple[noteimages.Ref, ...] | str:
    raw = body.get("images", [])
    if not isinstance(raw, list) or len(raw) > MAX_IMAGES:
        return f"images must be a list of at most {MAX_IMAGES}"
    try:
        return noteimages.parse(raw)
    except noteimages.ImageError as exc:
        return str(exc)


def _keys(body: dict[str, Any], required: set[str], optional: set[str]) -> str | None:
    if required <= set(body) <= required | optional:
        return None
    shown = ", ".join([*sorted(required), *(f"{k}?" for k in sorted(optional))])
    return f"body must be exactly {{{shown}}}"


def _turn(verb: str, body: object) -> dict[str, Any] | str:
    """Run send, new or stop on a checked body; return the result payload, or why the body is bad (a 400)."""
    if not isinstance(body, dict):
        return "body must be a JSON object"
    if verb == "stop":
        if (bad := _keys(body, {"id"}, set())) is not None:
            return bad
        sid = api.canonical_id(body["id"])
        return "id must be a session id" if sid is None else to_payload(phoneturn.stop(sid))
    required = {"id", "text"} if verb == "send" else {"repo", "model", "text"}
    if (bad := _keys(body, required, {"images"}) or _text(body)) is not None:
        return bad
    images = _images(body)
    if isinstance(images, str):
        return images
    if verb == "send":
        sid = api.canonical_id(body["id"])
        return (
            "id must be a session id"
            if sid is None
            else to_payload(phoneturn.send(sid, body["text"], images))
        )
    if not isinstance(body["repo"], str) or not REPO.fullmatch(body["repo"]):
        return "repo must be owner/name"
    if not isinstance(body["model"], str) or body["model"] == modelpick.DEFAULT or not modelpick.known(body["model"]):
        return f"model must be one of {', '.join(modelpick.ids()[:-1])}"
    return to_payload(phoneturn.new(body["repo"], modelpick.resolve(body["model"]), body["text"], images))


def _term(verb: str, body: object) -> dict[str, Any] | str:  # noqa: PLR0911 - one return per refusal
    """Run term (Send), open, answer (Allow, Deny) or end (Done) on a session card; return the payload, or why the body is bad."""
    if not isinstance(body, dict):
        return "body must be a JSON object"
    required = {"term": {"id", "text"}, "answer": {"id", "ask", "allow"}}.get(verb, {"id"})
    bad = _keys(body, required, {"term": {"images"}, "open": {"what"}}.get(verb, set()))
    if bad is not None or (verb == "term" and (bad := _text(body)) is not None):
        return bad
    sid = api.canonical_id(body["id"])
    if sid is None:
        return "id must be a session id"
    if verb == "open" and "what" in body:
        if body["what"] not in ("file", "folder"):
            return "what must be file or folder"
        return to_payload(termsession.open_made(sid, folder=body["what"] == "folder"))
    if verb == "open":
        return to_payload(termsession.open_window(sid))
    if verb == "answer":
        if not isinstance(body["ask"], str) or not isinstance(body["allow"], bool):
            return "ask must be a string and allow a boolean"
        return to_payload(termsession.answer(sid, body["ask"], allow=body["allow"]))
    if verb == "end":
        return to_payload(termsession.done(sid))
    images = _images(body)
    if isinstance(images, str):
        return images
    try:
        return to_payload(termsession.send(sid, body["text"], images))
    except noteimages.ImageError as exc:
        return str(exc)


def _board_hosted(session_id: str) -> Path | None:
    """Return the transcript of a session the board runs for a card (not in the sessions scan), if any.

    A card's terminal session works in its run dir, so its transcript sits under that cwd's project dir; the
    card drawer shows it as a session drawer shows his own (kuhy, 2026-12-14: every card in one format).
    """
    return next(iter(sorted(api.projects_dir().glob(f"*/{session_id}.jsonl"))), None)


WAIT_S = 20.0  # the longest a ?wait=1 read holds its request open
WATCH_S = 0.1  # how often it looks at the transcript's size meanwhile


def grown(path: Path, end: int, limit: float = WAIT_S, step: float = WATCH_S) -> bool:
    """Wait until a whole line is written past `end` bytes, at most `limit` s; True when one was.

    kuhy, 2026-12-15: "why read every n seconds? Just watch it and once claude posts something ... show it".
    The page asks again at once after each answer, so a new line shows within `step` s of being written.
    """
    deadline, seen = time.monotonic() + limit, end
    while True:
        try:
            size = path.stat().st_size
            if size > seen:  # a whole new line: a line still being written is not served yet
                with path.open("rb") as handle:
                    handle.seek(end)
                    if b"\n" in handle.read(size - end):
                        return True
                seen = size
        except OSError:
            return False
        if time.monotonic() >= deadline:
            return False
        time.sleep(step)


def transcript_page(session_id: str, query: str) -> Reply:
    """Serve one page of a session's transcript; opening it clears the session's `waiting`."""
    if api.canonical_id(session_id) is None:
        return error_reply("bad_request", "id must be a lowercase hyphenated UUID")
    params = parse_qs(query, keep_blank_values=True)
    wait = params.pop("wait", None) == ["1"]  # ?after=<end>&wait=1: answer once the transcript grows (long poll)
    if not set(params) <= {"before", "after"} or len(params) > 1 or any(len(v) != 1 for v in params.values()):
        return error_reply("bad_request", "at most one of ?before=<start> or ?after=<end>")
    offsets = {k: v[0] for k, v in params.items()}
    if any(not OFFSET.fullmatch(v) for v in offsets.values()):
        return error_reply("bad_request", "an offset is a byte count")
    session = api.find(session_id)
    path = (Path(session.path) if session.path else None) if session is not None else _board_hosted(session_id)
    fresh = path is None and api.live_state(session_id) is not None  # its claude runs and wrote nothing yet
    if session is None and path is None and not fresh:
        return error_reply("not_found", "no such session: its transcript is not on this PC (deleted, or never written)")
    before, after = (int(offsets[k]) if k in offsets else None for k in ("before", "after"))
    if wait and after is not None and path is not None:
        grown(path, after)
    try:
        found = transcript.page(path, before, after)
    except transcript.OffsetError as exc:
        return error_reply("bad_request", str(exc))
    rows = phonestore.settle()
    phonestore.mark_seen((session_id,))
    row = rows.get(session_id)
    running = (row is not None and row["state"] == phonestore.RUNNING) or api.live_state(session_id) == "busy"
    # `fresh` reads as running, so an open sheet reads on: "deleted, or never written" stayed on it for good
    running = running or fresh or (path is not None and remote.awaited(session_id, path))
    return json_reply({"id": session_id, **found, "running": running})


def handle_post(host: Host, found: re.Match[str], raw: bytes) -> Reply:
    """Run the mutation the path names on the JSON body (an empty body is `{}`)."""
    try:
        body = json.loads(raw) if raw else {}
    except ValueError:
        return error_reply("bad_request", "body is not valid JSON")
    if found.group(1) in TURN_VERBS | TERM_VERBS:
        answer = (_turn if found.group(1) in TURN_VERBS else _term)(found.group(1), body)
        return error_reply("bad_request", answer) if isinstance(answer, str) else json_reply(answer)
    board = _board(host) if found.group(1) == "handoff" else None
    payload = router.mutate(host.sessions_runner, found.group(1), body, board)
    assert payload is not None  # noqa: S101 - POST_PATH only matches known names
    return json_reply(payload)
