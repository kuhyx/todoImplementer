"""The OmniRoute reconnect panel's API (T2636, `gateway.connect`, DOCS-tracking.md).

GET `/api/gateway/connections` lists the gateway's provider connections. POST
`/api/gateway/connections/<id>/key` takes `{key}`, a new API key for that connection. POST
`/api/gateway/connections/<id>/test` with `{}` tests it again. Both POSTs answer `{ok: true, connection}`
with the fresh row. POST `.../signin` and `.../check` with `{}` start and follow a device-code sign-in
(T2639, `gateway.signin`) and answer `{ok: true, signin}`. The POSTs pass the same Origin and CSRF checks as
every other POST (`routes.post`). A gateway that cannot be reached is `upstream_unavailable`.
"""

from __future__ import annotations

import json
import re
import time

from todoimpl.gateway import connect, signin
from todoimpl.gateway.client import Client, GatewayError

from .reply import Reply, error_reply, json_reply

GET_PATH = "/api/gateway/connections"
POST_PATH = re.compile(r"/api/gateway/connections/([^/]+)/(key|test|signin|check)")
TIMEOUT = 20.0  # a provider test calls the provider itself: longer than the strip's 2 s reads


def listing() -> Reply:
    """Answer GET: `{ok: true, connections, dashboard}`."""
    try:
        return json_reply({"ok": True, **connect.listing(Client(timeout=TIMEOUT), time.time())})
    except GatewayError as exc:
        return error_reply("upstream_unavailable", f"OmniRoute: {exc}")


def handle_post(found: re.Match[str], raw: bytes) -> Reply:
    """Answer POST key or test for the connection the path names."""
    conn_id, verb = found.group(1), found.group(2)
    try:
        body = json.loads(raw) if raw else {}
    except ValueError:
        return error_reply("bad_request", "body is not valid JSON")
    want = {"key"} if verb == "key" else set()
    if not isinstance(body, dict) or set(body) != want or (want and not isinstance(body["key"], str)):
        shape = "{key: string}" if verb == "key" else "{}"
        return error_reply("bad_request", f"body must be exactly {shape}")
    client, now = Client(timeout=TIMEOUT), time.time()
    try:
        if verb in ("signin", "check"):
            run = signin.start if verb == "signin" else signin.check
            return json_reply({"ok": True, "signin": run(client, conn_id, now)})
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
