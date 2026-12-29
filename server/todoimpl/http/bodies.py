"""Request-body checks mirroring contracts/requests.schema.json (stdlib only, no jsonschema at runtime)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

from todoimpl import effortpick, modelpick
from todoimpl.board.prioaction import LEVELS
from todoimpl.newtask import noteimages

QUESTION_ID = re.compile(r"Q[0-9]+")
MAX_TEXT = 20000
MAX_DONE = 2000  # the Done when input: how kuhy tells the work is done (56478566)
NO_ANSWERS = "answer at least one question"
ACTIONS = (
    "start",
    "spec-answers",
    "spec-ok",
    "send",
    "ship",
    "cancel",
    "lesson-approve",
    "go",
    "rerun",
    "allow",
    "deny",
    "wont",
    "done-manually",
    "model",
    "effort",
    "priority",
    "open",
    "open-file",
    "open-folder",
    "done-when",
)
# Clicks that act on the PC's own screen, so the phone relay never offers them (term/opener.py).
PC_ONLY = frozenset({"open", "open-file", "open-folder"})


def parse(raw: bytes) -> dict[str, Any] | str:
    """Return the JSON object in `raw` (empty means {}), or why it is not one."""
    try:
        body = json.loads(raw) if raw else {}
    except ValueError:
        return "body is not valid JSON"
    return body if isinstance(body, dict) else "body must be a JSON object"


def _only(body: dict[str, Any], key: str) -> str | None:
    return None if set(body) == {key} else f"body must be exactly {{{key}}}"


def _answers(body: dict[str, Any]) -> str | None:
    answers = body.get("answers", {})
    if set(body) <= {"answers"} and isinstance(answers, dict) and not any(answers.values()):
        return NO_ANSWERS  # RTDB prunes an empty map, so the phone's empty send arrives as {}
    if (bad := _only(body, "answers")) is not None:
        return bad
    if not isinstance(answers, dict):
        return "answers must be an object"
    ok = all(QUESTION_ID.fullmatch(k) and isinstance(v, str) and v for k, v in answers.items())
    return None if ok else "answers must map Q<n> to non-empty text"


def _text(body: dict[str, Any]) -> str | None:
    if "text" not in body or not set(body) <= {"text", "images"}:
        return "body must be {text, images?}"
    text = body["text"]
    if not isinstance(text, str) or not 1 <= len(text) <= MAX_TEXT:
        return f"text must be 1..{MAX_TEXT} characters"
    try:
        images(body)
    except noteimages.ImageError as exc:
        return str(exc)
    return None


def images(body: dict[str, Any]) -> tuple[noteimages.Ref, ...]:
    """Return a send body's `[Image #N]` refs in order; raise ImageError on a bad one."""
    return noteimages.parse(body.get("images", []))


def _lesson(body: dict[str, Any]) -> str | None:
    if (bad := _only(body, "lesson_id")) is not None:
        return bad
    lesson = body["lesson_id"]
    return None if isinstance(lesson, str) and lesson else "lesson_id must be non-empty text"


def _start(body: dict[str, Any]) -> str | None:
    if not body:
        return None
    if (bad := _only(body, "auto_ship")) is not None:
        return bad
    return None if isinstance(body["auto_ship"], bool) else "auto_ship must be true or false"


def _model(body: dict[str, Any]) -> str | None:
    if (bad := _only(body, "model")) is not None:
        return bad
    ok = isinstance(body["model"], str) and modelpick.known(body["model"])
    return None if ok else f"model must be one of {', '.join(modelpick.ids())}"


def _prompt(body: dict[str, Any]) -> str | None:
    if (bad := _only(body, "ask")) is not None:
        return bad
    return None if isinstance(body["ask"], str) and body["ask"] else "ask must be the id of the prompt shown"


def _effort(body: dict[str, Any]) -> str | None:
    if (bad := _only(body, "effort")) is not None:
        return bad
    return None if body["effort"] in effortpick.IDS else f"effort must be one of {', '.join(effortpick.IDS)}"


def _priority(body: dict[str, Any]) -> str | None:
    if (bad := _only(body, "priority")) is not None:
        return bad
    return None if body["priority"] in LEVELS else f"priority must be one of {', '.join(LEVELS)}"


def _done(body: dict[str, Any]) -> str | None:
    if (bad := _only(body, "text")) is not None:
        return bad
    text = body["text"]
    ok = isinstance(text, str) and text.strip() and len(text) <= MAX_DONE
    return None if ok else f"text must be 1..{MAX_DONE} characters"


CHECKS: dict[str, Callable[[dict[str, Any]], str | None]] = {
    "start": _start,
    "spec-answers": _answers,
    "send": _text,
    "lesson-approve": _lesson,
    "model": _model,
    "effort": _effort,
    "allow": _prompt,
    "deny": _prompt,
    "priority": _priority,
    "done-when": _done,
}


def check(action: str, body: dict[str, Any]) -> str | None:
    """Return what is wrong with the body for this action, or None when it is valid."""
    if (found := CHECKS.get(action)) is not None:
        return found(body)
    return None if not body else "body must be empty"
