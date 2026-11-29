"""Sign a provider in from the board, with no key to copy (T2639, DOCS-tracking.md, "Getting a key").

kilo-gateway's login expires now and then (2026-11-29). Before this, kuhy had to find Kilo's key page, make a
key, copy it and paste it into `/gateway`. Kilo has a device-code sign-in (`keypages.DEVICE`), so the board
now does every step but the approval:

1. `start`: the board asks Kilo for a code and hands the page Kilo's approve URL (the code is already in it).
   The page opens that URL in a new tab, where kuhy signs in to Kilo if needed and presses approve.
2. `check`: the page asks every few seconds, and the board asks Kilo once each time. Once the code is approved,
   the board saves the token as the connection's key (`connect.set_key`) and runs the gateway's test, the same
   path as a pasted key, then starts the health unit after a green test.

At most one sign-in per connection; a new `start` replaces it. A pending sign-in lives only in this process's
memory, so a server restart drops it and the page starts again. The token is never logged, stored by the board
or echoed: only the fresh row goes back.
"""

from __future__ import annotations

import json
import logging
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from . import connect
from .client import Client
from .keypages import DEVICE

log = logging.getLogger("todoimpl.gateway")
TIMEOUT = 15.0
CODE_CHARS = 200


@dataclass(frozen=True)
class Pending:
    """One sign-in waiting for kuhy's approval."""

    poll: str  # the provider's poll URL for this code
    url: str  # the approve page kuhy opens
    code: str  # the code that page shows, for kuhy to compare
    expires: float


_pending: dict[str, Pending] = {}
_lock = threading.Lock()


def _call(url: str, body: object = None) -> tuple[int, Any]:
    """Send one request to the provider; return (HTTP status, JSON or None). 0 means it could not be reached."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(  # noqa: S310 - fixed https endpoints from keypages.DEVICE
        url, data=data, headers={"content-type": "application/json", "user-agent": "todoImplementer"}
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as reply:  # noqa: S310
            status, raw = reply.status, reply.read()
    except urllib.error.HTTPError as exc:
        return exc.code, None
    except OSError as exc:
        log.info("gateway sign-in: %s unreachable (%s)", urlsplit(url).netloc, type(exc).__name__)
        return 0, None
    try:
        return status, json.loads(raw) if raw else None
    except ValueError:
        return status, None


def _answer(state: str, pending: Pending | None = None, message: str = "", row: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "state": state,
        "url": pending.url if pending else "",
        "code": pending.code if pending else "",
        "expires": pending.expires if pending else None,
        "message": message,
        "connection": row,
    }


def _signable(client: Client, conn_id: str) -> str:
    """Return the device-code start URL for this connection; ConnectError when it has none."""
    conn = connect.find(client, conn_id)
    start_url = DEVICE.get(str(conn.get("provider")))
    if start_url is None or conn.get("authType") != "apikey":
        msg = "the board cannot sign this provider in: open its key page and paste a key"
        raise connect.ConnectError(msg)
    return start_url


def start(client: Client, conn_id: str, now: float) -> dict[str, Any]:
    """Start a device-code sign-in for `conn_id`; return the approve URL and code (state waiting)."""
    start_url = _signable(client, conn_id)
    status, data = _call(start_url, {})
    got = data if isinstance(data, dict) else {}
    code, url, user_code = got.get("code"), got.get("verificationUrl"), got.get("user_code")
    if status != 200 or not isinstance(code, str) or not code or not isinstance(url, str):  # noqa: PLR2004
        msg = f"the provider did not start a sign-in ({f'HTTP {status}' if status else 'unreachable'})"
        raise connect.ConnectError(msg)
    if urlsplit(url).scheme != "https" or "/" in code:
        msg = "the provider answered an unexpected sign-in link"
        raise connect.ConnectError(msg)
    expires_in = got.get("expiresIn")
    life = float(expires_in) if isinstance(expires_in, int | float) and expires_in > 0 else 600.0
    shown = str(user_code)[:CODE_CHARS] if isinstance(user_code, str) else ""
    pending = Pending(poll=f"{start_url}/{code}", url=url, code=shown, expires=now + life)
    with _lock:
        _pending[conn_id] = pending
    log.info("gateway sign-in started for %s", conn_id)
    return _answer("waiting", pending)


def check(client: Client, conn_id: str, now: float) -> dict[str, Any]:
    """Ask the provider once about this connection's sign-in; save the token once it is approved."""
    connect.find(client, conn_id)
    with _lock:
        pending = _pending.get(conn_id)
    if pending is None:
        return _answer("none", message="no sign-in is waiting: start one")
    if now >= pending.expires:
        _drop(conn_id, pending)
        return _answer("expired", message="the code expired before it was approved: start again")
    status, data = _call(pending.poll)
    got = data if isinstance(data, dict) else {}
    token = got.get("token")
    if status == 200 and got.get("status") == "approved" and isinstance(token, str) and token:  # noqa: PLR2004
        if not _drop(conn_id, pending):  # another check already saved this token
            return _answer("waiting", pending)
        row = connect.set_key(client, conn_id, token, now)
        log.info("gateway sign-in approved for %s: token saved", conn_id)
        return _answer("done", row=row)
    ends = {403: ("denied", "the sign-in was denied on the provider's page"), 410: ("expired", "the code expired: start again")}
    if status in ends:
        _drop(conn_id, pending)
        return _answer(ends[status][0], message=ends[status][1])
    return _answer("waiting", pending)  # 202, or a passing hiccup: the next check asks again


def _drop(conn_id: str, pending: Pending) -> bool:
    """Forget this sign-in if it is still the current one; return whether it was."""
    with _lock:
        if _pending.get(conn_id) is pending:
            del _pending[conn_id]
            return True
    return False
