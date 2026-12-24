"""POST /api/settings/*: the global settings (not task-scoped, so not in ACTION_PATH)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from todoimpl import runoverride

from .reply import Reply, error_reply, json_reply

if TYPE_CHECKING:
    from .backend import Backend

PATH = "/api/settings/credits-fallback"
OVERRIDE_PATH = "/api/settings/run-override"


def handle(backend: Backend, raw: bytes) -> Reply:
    """Validate `{enabled: bool}` (contracts/requests.schema.json credits_fallback) and store it."""
    try:
        body = json.loads(raw) if raw else {}
    except ValueError:
        return error_reply("bad_request", "body is not valid JSON")
    if not isinstance(body, dict) or set(body) != {"enabled"} or not isinstance(body["enabled"], bool):
        return error_reply("bad_request", "body must be exactly {enabled: true or false}")
    return json_reply({"ok": True, "credits": backend.set_credits_fallback(enabled=body["enabled"])})


def handle_override(backend: Backend, raw: bytes) -> Reply:
    """Validate `{model, effort, hours}` (contracts/requests.schema.json run_override) and store it."""
    try:
        body = json.loads(raw) if raw else {}
    except ValueError:
        return error_reply("bad_request", "body is not valid JSON")
    if (wrong := runoverride.problem(body)) is not None:
        return error_reply("bad_request", wrong)
    now = backend.set_run_override(model=body["model"], effort=body["effort"], hours=body.get("hours"))
    return json_reply({"ok": True, "run_override": now})
