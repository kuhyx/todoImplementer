"""Reconnect an OmniRoute provider from the board (T2636, DOCS-tracking.md, "Reconnecting a provider").

An expired login (kilo-gateway: `testStatus: expired`, 401 "sign in again") drops that provider out of the
free combo until someone reconnects it. That used to mean the OmniRoute dashboard and its admin password.
Now the board's `/gateway` page lists every connection (`listing`). For an API-key connection it takes a new
key (`set_key`: `PUT /api/providers/<id>`, then the gateway's own test). Any connection can be tested again
(`retest`). An OAuth login still needs the browser flow, so its row links the dashboard. After a green test
the health unit runs at once (`HEALTH_UNIT`), so the combo takes the provider back within seconds instead of
on its 10 minute timer. OmniRoute's test passes a logged-out kilo-gateway, so a login the gateway saw dead
reads failing here (`dead_logins`) until that unit's real request through it answers (T2638). Each row also
says where its key is made (`keyPage`) and whether the board can sign it in itself (`signIn`, `signin.py`, T2639).

Nothing secret goes back to the page: a row has only whitelisted fields (as in `snapshot`). The key is sent to
the gateway once and is never logged, stored or echoed.
"""

from __future__ import annotations

import logging
import re
import subprocess
from typing import Any

from todoimpl.runner import units

from .client import Client, GatewayError
from .keypages import can_sign_in, key_page
from .snapshot import DEAD_WHY, OK_STATUS, connection_state, dead_logins, parse_time

log = logging.getLogger("todoimpl.gateway")
HEALTH_UNIT = "omniroute-health.service"  # syncs the free combo with the live providers (~/src/utils)
DASHBOARD = "/dashboard/providers"
ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
MAX_KEY = 4096
ERROR_CHARS = 200
CHECKING = (
    "OmniRoute's test passed; the gateway now tries one real request through it: reload in a few seconds"
)


class ConnectError(Exception):
    """A reconnect the board refused or the gateway failed; safe to show (no key, no URL query)."""


def _rows(client: Client) -> list[dict[str, Any]]:
    raw = client.admin("/api/providers")
    found = raw.get("connections") if isinstance(raw, dict) else None
    return [c for c in found if isinstance(c, dict)] if isinstance(found, list) else []


def _row(conn: dict[str, Any], now: float, dead: frozenset[str]) -> dict[str, Any]:
    """One connection for the page; a login the gateway keeps out reads failing whatever OmniRoute says (T2638)."""
    state, until = connection_state(conn, now, dead)
    error = str(conn.get("lastError") or "")[:ERROR_CHARS] if state in ("failing", "off") else ""
    if str(conn.get("provider")) in dead and conn.get("testStatus") in OK_STATUS:
        error = DEAD_WHY
    provider = str(conn.get("provider") or "?")
    return {
        "id": str(conn.get("id") or ""),
        "provider": provider,
        "name": str(conn.get("name") or conn.get("provider") or "?"),
        "auth": "apikey" if conn.get("authType") == "apikey" else str(conn.get("authType") or "other"),
        "state": state,
        "status": str(conn.get("testStatus") or ""),
        "until": until,
        "error": error,
        "tested": parse_time(conn.get("lastTested")),
        "keyPage": key_page(provider),  # T2639: where this provider's key is made
        "signIn": conn.get("authType") == "apikey" and can_sign_in(provider),
    }


def listing(client: Client, now: float) -> dict[str, Any]:
    """Return every connection (failing first, then by name) and the dashboard URL for OAuth logins."""
    dead = dead_logins()
    rows = [_row(c, now, dead) for c in _rows(client)]
    rank = {"failing": 0, "off": 1, "cooling": 2, "ok": 3}
    rows.sort(key=lambda r: (rank.get(r["state"], 4), r["name"].lower(), r["id"]))
    return {"connections": rows, "dashboard": client.base + DASHBOARD}


def find(client: Client, conn_id: str) -> dict[str, Any]:
    """Return the gateway's connection `conn_id`; ConnectError for a malformed or unknown id."""
    if not ID.fullmatch(conn_id):
        msg = "no such connection"
        raise ConnectError(msg)
    for conn in _rows(client):
        if str(conn.get("id")) == conn_id:
            return conn
    msg = "no such connection"
    raise ConnectError(msg)


def _test(client: Client, conn_id: str, now: float) -> dict[str, Any]:
    """Run the gateway's own test of one connection, then return its fresh row (and kick the combo sync)."""
    try:
        client.admin(f"/api/providers/{conn_id}/test", {}, "POST")
    except GatewayError as exc:  # a red test answers non-2xx on some providers: the row says what is wrong
        log.info("gateway test of %s: %s", conn_id, exc)
    conn = find(client, conn_id)
    passed = connection_state(conn, now)[0] in ("ok", "cooling")
    if passed:
        _sync()
    row = _row(conn, now, dead := dead_logins())
    if passed and row["provider"] in dead:  # the sync's own real request decides; it takes a few seconds
        row["error"] = CHECKING
    return row


def _sync() -> None:
    """Start the gateway health unit so the free combo takes a reconnected provider back now."""
    try:
        subprocess.run(  # noqa: S603 - fixed argv, no shell
            [units.tool(), "--user", "start", "--no-block", HEALTH_UNIT],
            capture_output=True, timeout=10, check=False,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("gateway: %s not started: %s", HEALTH_UNIT, exc)


def retest(client: Client, conn_id: str, now: float) -> dict[str, Any]:
    """Test one connection again; return its row."""
    find(client, conn_id)
    return _test(client, conn_id, now)


def set_key(client: Client, conn_id: str, key: str, now: float) -> dict[str, Any]:
    """Give an API-key connection a new key, test it, return its row; ConnectError for a refused request."""
    key = key.strip()
    if not key or len(key) > MAX_KEY or any(ch.isspace() for ch in key):
        msg = f"the key must be one line with no spaces, 1 to {MAX_KEY} characters"
        raise ConnectError(msg)
    conn = find(client, conn_id)
    if conn.get("authType") != "apikey":
        msg = "this connection logs in with OAuth: reconnect it in the OmniRoute dashboard"
        raise ConnectError(msg)
    try:
        client.admin(f"/api/providers/{conn_id}", {"apiKey": key}, "PUT")
    except GatewayError as exc:
        msg = f"the gateway did not take the key ({exc})"
        raise ConnectError(msg) from exc
    log.info("gateway: new key for %s (%s)", conn.get("name") or conn_id, conn_id)
    return _test(client, conn_id, now)
