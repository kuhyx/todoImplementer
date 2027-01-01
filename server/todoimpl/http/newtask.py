"""POST /api/new-task: kuhy's own task for a repo, with images, then that repo card's own Start click.

Request: contracts/requests.schema.json `new_task`; answer: response.schema.json (`note`, `started`, `task`).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from http import HTTPStatus
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from todoimpl import manyrepo, notesize
from todoimpl.board.types import is_manual
from todoimpl.newtask import noteimages, titles

from .bodies import MAX_TEXT, parse
from .reply import Reply, error_reply, json_reply

if TYPE_CHECKING:
    from collections.abc import Callable

    from .backend import Backend

PATH = "/api/new-task"
MB = 1024 * 1024
MAX_BODY = 40 * MB  # 8 inline images of up to 6 MB each, base64 (4/3), plus the text
MAX_IMAGES = noteimages.MAX_IMAGES
MAX_IMAGE = noteimages.MAX_INLINE
# relay kinds that may carry image bytes
BIG_KINDS = frozenset({"new_task", "task_send", "image_upload", "session_send", "session_new"})
SEND_PATH = re.compile(r"/api/task/[^/]+/send")
SESSION_TURN_PATHS = frozenset({"/api/sessions/send", "/api/sessions/new"})  # contracts/sessions.schema.json
MAX_TITLE = 200
MAX_REPOS = 100  # of one task (90e6bbdc-0)
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
KEYS = frozenset({"repo", "repos", "title", "body", "images", "files"})
FILE_ID = re.compile(r"[0-9a-f]{32}")
MAX_FILES = 1000  # ids only; the real cap is uploads.MAX_TASK bytes


@dataclass(frozen=True)
class NewTask:
    """A checked request: repo "" for none, title and body stripped, images `[Image #N]` refs, files ids."""

    repo: str
    title: str
    body: str
    images: tuple[noteimages.Ref, ...]
    files: tuple[str, ...] = ()
    priority: str = "medium"  # the board's own notes may file higher (the token optimization: high)
    repos: tuple[str, ...] = ()  # two or more: one task over them all, and `repo` is "" (90e6bbdc-0)


@runtime_checkable
class NewTaskApi(Protocol):
    """What the route needs from the service; its refusals are BackendError."""

    def create(self, task: NewTask) -> tuple[str, str | None]:
        """Add the task; return (note id8, the card id that now holds it; None for a repo-less note)."""
        ...


def _files(raw: object) -> tuple[str, ...] | str:
    if not isinstance(raw, list) or len(raw) > MAX_FILES:
        return f"files must be at most {MAX_FILES} distinct upload ids"
    ids = tuple(i for i in raw if isinstance(i, str) and FILE_ID.fullmatch(i))
    return ids if len(ids) == len(raw) == len(set(ids)) else _files(None)


def _attachments(body: dict[str, Any]) -> tuple[tuple[noteimages.Ref, ...], tuple[str, ...]] | str:
    try:
        images = noteimages.parse(body.get("images", []))
    except noteimages.ImageError as exc:
        return str(exc)
    files = _files(body.get("files", []))
    return files if isinstance(files, str) else (images, files)


def _repos(body: dict[str, Any]) -> tuple[str, tuple[str, ...]] | str:
    """Return the request's one repo ("" for none) and its many; a list of one is that one repo."""
    repo, many = body.get("repo", ""), body.get("repos", [])
    if not isinstance(repo, str) or (repo and not REPO.fullmatch(repo)):
        return "repo must look like owner/name"
    good = isinstance(many, list) and all(isinstance(r, str) and REPO.fullmatch(r) for r in many)
    if not good or len(many) > MAX_REPOS or len({r.lower() for r in many}) != len(many):
        return f"repos must be at most {MAX_REPOS} distinct owner/name"
    if repo and many:
        return "give repo or repos, not both"
    return (many[0], ()) if len(many) == 1 else (repo, tuple(many))


def big(path: str) -> bool:
    """Tell whether a POST to `path` may carry inline images, so it gets the 40 MB cap (T2322)."""
    return path == PATH or SEND_PATH.fullmatch(path) is not None or path in SESSION_TURN_PATHS


def _title(title: object) -> str | None:
    ok = (
        isinstance(title, str) and title.strip() and len(title) <= MAX_TITLE and not {"\n", "\r"} & set(title)
    )
    return title.strip() if ok and isinstance(title, str) else None


def check(raw: bytes) -> NewTask | str:
    """Return the checked request, or what is wrong with it."""
    body: dict[str, Any] | str = parse(raw)
    if isinstance(body, str):
        return body
    if not {"title"} <= set(body) <= KEYS:
        return "body must be {repos? or repo?, title, body?, images?, files?}"
    if isinstance(where := _repos(body), str):
        return where
    text = body.get("body", "")
    if (title := _title(body["title"])) is None:
        return f"title must be 1..{MAX_TITLE} characters on one line"
    if not isinstance(text, str) or len(text) > MAX_TEXT:
        return f"body must be text of at most {MAX_TEXT} characters"
    if not notesize.fits(body["title"], manyrepo.with_repos(text, where[1]) if where[1] else text):  # kuhy's 15 KB note cap (T2647)
        return notesize.TOO_BIG
    attached = _attachments(body)
    title, text = titles.retitle(title, text.strip(), MAX_TITLE)  # never an `[Image #1]` title (T2481)
    return attached if isinstance(attached, str) else NewTask(where[0], title, text, *attached, repos=where[1])


def handle(backend: Backend, raw: bytes, start: Callable[[str, str], Reply]) -> Reply:
    """Create the task, then press the card's Start; an open session on the card is told the part at once.

    `started` says whether Claude has it. If not (the session shows a dialog, holds a draft) it follows.

    A MANUAL WORK REQUIRED task presses nothing: it joins the repo card beside Claude's parts (T2114). A task
    with no repo is a repo-less note that triage routes; the answer then has no `task` (T2347). A task for
    several repos is one card, started like any other (90e6bbdc-0).
    """
    api = getattr(backend, "new_task_service", None)
    if not isinstance(api, NewTaskApi):
        return error_reply("not_found", "no such route")
    task = check(raw)
    if isinstance(task, str):
        return error_reply("bad_request", task)
    note, card = api.create(task)
    if card is None:  # a repo-less note: triage files it (DOCS-triage.md); nothing to start (T2347)
        return json_reply({"ok": True, "note": note, "started": False})
    started = None if is_manual(task.title) else start(card, task.title)
    if started is not None and started.status == HTTPStatus.OK:
        return json_reply(
            {"ok": True, "note": note, "started": True, "task": json.loads(started.body)["task"]}
        )
    detail = backend.task(card)
    if detail is None:
        return error_reply("not_found", f"note {note} got the task, but card {card} is not on the board yet")
    return json_reply({"ok": True, "note": note, "started": False, "task": detail["card"]})
