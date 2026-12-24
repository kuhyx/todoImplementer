"""Routing and request handling, free of sockets: strings and bytes in, Reply or SseReply out."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlsplit

from todoimpl.sessions.commands import CommandRunner, SubprocessRunner
from todoimpl.tokens_api import router as tokens_api
from todoimpl.version import __version__

from . import asks as asks_http
from . import boardpost, bodies, getroutes, issues, newtask, partedit, still, still_sessions
from . import merge as merge_http
from . import sessions as sessions_http
from .auth import check_post
from .backend import ERROR_CODES, BackendError
from .kept import Kept
from .late import Late
from .reply import Reply, error_reply, json_reply
from .still import Still
from .tokens_kept import TokensKept

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from .backend import Backend
    from .static import StaticSite

log = logging.getLogger("todoimpl.http")
CARD_ID = re.compile(r"[A-Za-z0-9]{8}-[0-9]+")  # <note id8>-<section index>, contracts item_id
SHOT_NAME = re.compile(r"(?:(?!\.{1,2}/)[\w.-]+/)*[\w.-]+\.png", re.ASCII)  # a/b.png, no dot segments
TASK_PATH = re.compile(r"/api/task/([^/]+)")
PLAN_WEEKS = tokens_api.PREFIX + "/plan-weeks"  # under the prefix: the relay's `tokens` kind brings it to the phone
SHOT_PATH = re.compile(r"/api/task/([^/]+)/shot/(.+)")
ACTION_PATH = re.compile(r"/api/task/([^/]+)/([a-z-]+)")
MAX_BODY = 256 * 1024
SNAPSHOT_KEYS = ("stage", "status", "column", "current", "needs", "actions")
STARTED = frozenset({"queued", "working", "paused_limit"})  # a Start already ran: a stale one gets the card
STATE_WORDS = {  # what kuhy reads on the card (web STATUS_LABEL), as "the card ..."
    "backlog": "is in Backlog",
    "yours": "is Yours",
    "cancelled": "is abandoned",
    "queued": "is queued",
    "working": "is working",
    "paused_limit": "is paused on the plan limit",
    "shipping": "is shipping",
    "waiting_phone_update": "is waiting for the phone",
    "needs_you": "needs you",
    "finished": "is finished",
    "done": "is done",
    "done_manually": "is done manually",
}


def not_offered(action: str, status: str, *, listed: bool = False) -> str:
    """Return why a card refuses an action it does not list (or lists disabled with no reason)."""
    state = STATE_WORDS.get(status, f"is {status}")
    return f"{action} {'is disabled' if listed else "isn't offered"}: the card {state}"


def _gate(action: str, card: dict[str, Any], body: dict[str, Any]) -> Reply | None:
    """Return the reply that ends a click before it runs: a refusal, or the card a stale Start already got."""
    offered = next((a for a in card["actions"] if a["id"] == action), None)
    started = card["status"] in STARTED
    if offered is None and action == "start" and started:  # lost to an earlier Start
        return json_reply({"ok": True, "task": card})
    if offered is None:
        return error_reply("disabled", not_offered(action, card["status"]))
    if not offered["enabled"]:
        return error_reply("disabled", offered["reason"] or not_offered(action, card["status"], listed=True))
    if body.get("auto_ship") is True and not (option := offered.get("option") or {}).get("enabled"):
        return error_reply("disabled", option.get("reason") or "Auto-ship is not offered here")
    return None


@dataclass(frozen=True)
class SseReply:
    """An event stream: the connect snapshot, then the live source, skipping activity up to last_seq."""

    snapshot: dict[str, Any]
    events: Iterator[dict[str, Any]]
    last_seq: int
    floor: int = 0  # the newest activity seq of an earlier cycle: a mirror drops what it holds (T2479)


def _guard[R: Reply | SseReply](call: Callable[[], R]) -> R | Reply:
    """Turn backend refusals and crashes into contract errors; crashes never leak their text."""
    try:
        return call()
    except BackendError as exc:
        return error_reply(exc.code if exc.code in ERROR_CODES else "internal", exc.message)
    except Exception:
        log.exception("request failed")
        return error_reply("internal", "internal error")


def _last_seq(header: str | None) -> int:
    try:
        return max(int(header or 0), 0)
    except ValueError:
        return 0


class Router:
    """Maps requests onto the Backend and the static site."""

    def __init__(
        self,
        backend: Backend,
        site: StaticSite,
        *,
        token: str,
        origins: tuple[str, ...],
        build: str,
        store: Path | None = None,
        share: float = 0.0,
    ) -> None:
        """Wire the collaborators; token and origins gate every POST; `share`: `kept.py`."""
        self.backend = backend
        self.site = site
        self.token = token
        self.origins = origins
        self.build = build
        self.kept = {
            "/api/board": Kept(
                lambda: _guard(lambda: json_reply(self.backend.board())),
                store and store / "board.json",
                version=build,
                share=share,
            ),
            "/api/usage": Kept(
                lambda: _guard(lambda: json_reply(self.backend.usage())),
                store and store / "usage.json",
                share=share,
            ),
            sessions_http.GET_PATH: Kept(lambda: _guard(lambda: sessions_http.listing(self)), share=share),
        }
        self.stills = {
            "/": Still(self.kept["/api/board"].glance, still.draw),
            "/sessions": Still(self.kept[sessions_http.GET_PATH].glance, still_sessions.draw),
        }
        self.tokens = TokensKept(lambda p, q: tokens_api.handle(p, q), store and store / "tokens")  # noqa: PLW0108 - read late
        self._simple: dict[str, Callable[[], Reply]] = {
            "/version": self._version,
            **{path: kept.get for path, kept in self.kept.items()},
            sessions_http.STATE_PATH: lambda: sessions_http.state(self),
        }
        self.sessions_runner: CommandRunner = SubprocessRunner()  # tests swap in a recorder

    def _version(self) -> Reply:
        """Name the build once the backend runs: the deploy script takes this answer as `the server is up`."""
        if isinstance(self.backend, Late):
            self.backend.loaded()
        return json_reply({"build": self.build, "version": __version__})

    def _merges(self) -> merge_http.MergeApi | None:
        """Return the merge service the backend carries (`merge_service`), None when it has none."""
        api = getattr(self.backend, "merge_service", None)
        return api if isinstance(api, merge_http.MergeApi) else None

    def _merge_get(self, path: str) -> Callable[[], Reply] | None:
        """Return the GET /api/merges handler when the backend has a merge service."""
        if path != merge_http.GET_PATH or (api := self._merges()) is None:  # the path first: `Late` waits
            return None
        return lambda: json_reply(api.suggestions())

    def held(self, target: str, tag: str | None, wait: float) -> Reply | None:
        """Answer a polled GET that waits for news: no answer equal to `tag` for `wait` s; None: not such a path."""
        kept = self.kept.get(target)
        return kept.held(tag, wait) if kept is not None and tag and wait > 0 else None

    def get(self, target: str, last_event_id: str | None = None, *, local: bool = False) -> Reply | SseReply:
        """Answer a GET: API route, SSE feed or static file; `local` is the gate's verdict on the Host."""
        parts = urlsplit(target)
        path = parts.path
        if path == "/api/live":
            return _guard(lambda: self._live(parse_qs(parts.query), _last_seq(last_event_id)))
        handler = (
            self._simple.get(path)
            or self._merge_get(path)
            or getroutes.route(path, self.backend, parts.query)
        )
        if handler is not None:
            return _guard(handler)
        if path == PLAN_WEEKS:
            return _guard(lambda: json_reply(self.backend.plan_weeks()))
        if path == tokens_api.PREFIX or path.startswith(tokens_api.PREFIX + "/"):
            return _guard(lambda: self.tokens.get(path, parts.query))
        if (reply := self._task_route(path, parts.query)) is not None:
            return reply
        if not path.startswith("/api/"):
            static = self.site.serve(path, local=local, still=self.stills.get(path))
            if static is not None:
                return static
        return error_reply("not_found", "no such route")

    def _task_route(self, path: str, query: str) -> Reply | SseReply | None:
        """Answer /api/task/<id> and its screenshots; None when path is neither."""
        if match := SHOT_PATH.fullmatch(path):
            return _guard(partial(self._shot, *match.groups()))
        if match := issues.PATH.fullmatch(path):
            return _guard(partial(issues.reply, self.backend, match.group(1)))
        if match := TASK_PATH.fullmatch(path):
            return _guard(lambda: self._task(match.group(1), diff=query != "diff=0"))
        return None

    def _task(self, id8: str, *, diff: bool) -> Reply:
        if not CARD_ID.fullmatch(id8):
            return error_reply("bad_request", "task id must look like abcd1234-0")
        detail = self.backend.task(id8, diff=diff)
        if detail is None:
            return error_reply("not_found", "unknown task")
        return json_reply(detail)

    def _shot(self, id8: str, name: str) -> Reply:
        if not CARD_ID.fullmatch(id8):
            return error_reply("bad_request", "task id must look like abcd1234-0")
        data = self.backend.shot(id8, name) if SHOT_NAME.fullmatch(name) else None
        if data is None:
            return error_reply("not_found", "no such screenshot")
        return Reply(200, data, "image/png", (("Cache-Control", "no-cache"),))

    def _live(self, query: dict[str, list[str]], last_seq: int) -> Reply | SseReply:
        ids = query.get("id", [])
        if len(ids) != 1 or not CARD_ID.fullmatch(ids[0]):
            return error_reply("bad_request", "exactly one task id (abcd1234-0) is required")
        detail = self.backend.task(ids[0])
        if detail is None:
            return error_reply("not_found", "unknown task")
        snapshot = {"type": "stage", **{key: detail["card"][key] for key in SNAPSHOT_KEYS}}
        return SseReply(snapshot, self.backend.subscribe(ids[0]), last_seq, self.backend.floor(ids[0]))

    def post(
        self,
        target: str,
        origin: str | None,
        token: str | None,
        length: str | None,
        read: Callable[[int], bytes],
    ) -> Reply:
        """Answer a POST. read(n) pulls the body; it is only called for a sane Content-Length."""
        try:
            size = int(length or 0)
        except ValueError:
            return error_reply("bad_request", "bad Content-Length", close=True)
        path = urlsplit(target).path
        cap = newtask.MAX_BODY if newtask.big(path) else MAX_BODY
        if size < 0 or size > cap:
            return error_reply(
                "bad_request", f"request body too large (over {cap // 1024} KB) or bad length", close=True
            )
        raw = read(size) if size else b""
        if (why := check_post(origin, token, expected=self.token, origins=self.origins)) is not None:
            return error_reply("forbidden", why)
        if path == newtask.PATH:  # create, then the card's own Start click through _action
            reply = _guard(
                lambda: newtask.handle(self.backend, raw, lambda card: _guard(partial(self.start_card, card)))
            )
        elif board_wide := boardpost.route(path, self.backend, raw):  # credits toggle, OmniRoute panel
            reply = _guard(board_wide)
        elif (found := merge_http.POST_PATH.fullmatch(path)) and (api := self._merges()) is not None:
            reply = _guard(lambda: merge_http.handle_post(api, found, raw))
        elif (hit := asks_http.POST_PATH.fullmatch(path)) and (ask := asks_http.api_of(self.backend)):
            reply = _guard(lambda: asks_http.handle_post(ask, hit, raw))
        elif mutation := sessions_http.POST_PATH.fullmatch(path):
            reply = _guard(lambda: sessions_http.handle_post(self, mutation, raw))
        elif edit := partedit.PATH.fullmatch(path):  # a part's own title and text (856c0f0a)
            reply = _guard(lambda: partedit.handle(self.backend, edit.group(1), raw))
        else:
            reply = _guard(lambda: self._action(path, raw))
        for kept in self.kept.values():
            kept.wrote()
        return reply

    def start_card(self, card: str) -> Reply:  # noqa: D102 - the card's own Start click
        return self._action(f"/api/task/{card}/start", b"")

    def _request(self, path: str, raw: bytes) -> tuple[str, str, dict[str, Any]] | Reply:
        """Resolve route, task id and body into (id8, action, body), or the refusal to send."""
        match = ACTION_PATH.fullmatch(path)
        if match is None or match.group(2) not in bodies.ACTIONS:
            return error_reply("not_found", "no such route")
        id8, action = match.groups()
        if not CARD_ID.fullmatch(id8):
            return error_reply("bad_request", "task id must look like abcd1234-0")
        body = bodies.parse(raw)
        if isinstance(body, str):
            return error_reply("bad_request", body)
        if (problem := bodies.check(action, body)) is not None:
            return error_reply("bad_request", problem)
        return id8, action, body

    def _action(self, path: str, raw: bytes) -> Reply:
        request = self._request(path, raw)
        if isinstance(request, Reply):
            return request
        id8, action, body = request
        detail = self.backend.task(id8, diff=False)
        if detail is None:
            return error_reply("not_found", "unknown task")
        if (gate := _gate(action, detail["card"], body)) is not None:
            return gate
        self._invoke(action, id8, body)
        fresh = self.backend.task(id8, diff=False) or detail
        return json_reply({"ok": True, "task": fresh["card"]})

    def _invoke(self, action: str, id8: str, body: dict[str, Any]) -> None:
        backend = self.backend
        match action:
            case "start":
                backend.start(id8, auto_ship=body.get("auto_ship"))
            case "spec-answers":
                backend.spec_answers(id8, body["answers"])
            case "send":
                backend.send(id8, body["text"], bodies.images(body))
            case "lesson-approve":
                backend.lesson_approve(id8, body["lesson_id"])
            case _:  # an id-only click, or `model` with its one keyword (bodies.check pins the body)
                getattr(backend, action.replace("-", "_"))(id8, **body)
