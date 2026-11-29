"""The OmniRoute reconnect panel's API (T2636, `gateway.connect`, DOCS-tracking.md).

GET `/api/gateway/connections` lists the gateway's provider connections. POST
`/api/gateway/connections/<id>/key` takes `{key}`, a new API key for that connection. POST
`/api/gateway/connections/<id>/test` with `{}` tests it again. Both POSTs answer `{ok: true, connection}`
with the fresh row. POST `.../signin` with `{}` or `{back}` (the page's origin) and `.../check` with `{}`
start and follow a sign-in (T2639 Kilo's device code, T2640 OpenRouter's PKCE; `gateway.signin`) and answer
`{ok: true, signin}`. GET `CALLBACK_PATH` is where OpenRouter sends the browser back: it saves the key and
redirects to `/gateway`. The POSTs pass the same Origin and CSRF checks as
every other POST (`routes.post`). A gateway that cannot be reached is `upstream_unavailable`.
"""

from __future__ import annotations

import json
import re
import time
from urllib.parse import parse_qs

from todoimpl.gateway import connect, pkce, signin
from todoimpl.gateway.client import Client, GatewayError

from .reply import Reply, error_reply, json_reply

GET_PATH = "/api/gateway/connections"
POST_PATH = re.compile(r"/api/gateway/connections/([^/]+)/(key|test|signin|check)")
CALLBACK_PATH = pkce.CALLBACK_PATH
TIMEOUT = 20.0  # a provider test calls the provider itself: longer than the strip's 2 s reads


def listing() -> Reply:
    """Answer GET: `{ok: true, connections, dashboard}`."""
    try:
        return json_reply({"ok": True, **connect.listing(Client(timeout=TIMEOUT), time.time())})
    except GatewayError as exc:
        return error_reply("upstream_unavailable", f"OmniRoute: {exc}")


def handle_post(found: re.Match[str], raw: bytes) -> Reply:
    """Answer POST key, test, signin or check for the connection the path names."""
    conn_id, verb = found.group(1), found.group(2)
    try:
        body = json.loads(raw) if raw else {}
    except ValueError:
        return error_reply("bad_request", "body is not valid JSON")
    if not _fits(verb, body):
        shape = {"key": "{key: string}", "signin": "{} or {back: string}"}.get(verb, "{}")
        return error_reply("bad_request", f"body must be exactly {shape}")
    client, now = Client(timeout=TIMEOUT), time.time()
    try:
        if verb in ("signin", "check"):
            back = body.get("back", "")
            start = verb == "signin"
            got = signin.start(client, conn_id, now, back) if start else signin.check(client, conn_id, now)
            return json_reply({"ok": True, "signin": got})
        row = (
            connect.set_key(client, conn_id, body["key"], now)
            if verb == "key"
            else connect.retest(client, conn_id, now)
        )
    except connect.ConnectError as exc:
        return error_reply("bad_request", str(exc))
    except GatewayError as exc:
        return error_reply("upstream_unavailable", f"OmniRoute: {exc}")
    return json_reply({"ok": True, "connection": row})


def _fits(verb: str, body: object) -> bool:
    """Return whether `body` is the shape `verb` takes: `{key}`, `{}` or `{back}` for signin, else `{}`."""
    if not isinstance(body, dict):
        return False
    allowed = [{"key"}] if verb == "key" else [set(), {"back"}] if verb == "signin" else [set()]
    return set(body) in allowed and all(isinstance(v, str) for v in body.values())


def landing(query: str) -> Reply:
    """Answer OpenRouter's callback: save the key and 303 to `/gateway`, or say in plain text why not."""
    got = parse_qs(query)
    nonce, code = got.get("state", [""])[0], got.get("code", [""])[0]
    if not nonce or not code:
        return _plain(
            400, "OpenRouter sent no sign-in code back (cancelled?): press sign in again on /gateway"
        )
    try:
        ended = signin.land(Client(timeout=TIMEOUT), nonce, code, time.time())
    except GatewayError as exc:
        return _plain(502, f"OmniRoute: {exc}")
    if ended["state"] == "done":
        return Reply(
            303, b"", "text/plain; charset=utf-8", (("Location", "/gateway"), ("Cache-Control", "no-store"))
        )
    return _plain(400, f"Sign-in not finished: {ended['message']}")


def _plain(status: int, text: str) -> Reply:
    return Reply(status, text.encode(), "text/plain; charset=utf-8", (("Cache-Control", "no-store"),))
