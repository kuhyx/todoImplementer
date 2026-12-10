"""The board turns the free credits back on by itself once the balance pays again (kuhy, 2026-12-10).

An empty balance switches the credits off (`setting.turn_off`, DOCS-credits-revive.md). No API
reads the balance with this key and `count_tokens` answers 200 at $0, so while that switch-off holds the
board sends the smallest paid request there is, at start and every `EVERY` s: one Haiku message with
`max_tokens` 1 (about $0.00001). A 200 means the balance pays: the credits go back on and the runs resting
`paused_limit` take them at their next queue tick (`chain.admits`). A balance error keeps them off; anything
else (network, 5xx, a bad key) proves nothing and keeps them off too. Never touched: kuhy's own toggle off,
a switch-off for another reason, and a written-down purchased balance (`credits_purchased_usd`), because a 200
could then be bought money. Raw HTTPS through the stdlib, as `batch.py`; the key is sent only as a header.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time

from todoimpl.apikey import store

from . import batch, errors, setting

log = logging.getLogger(__name__)

URL = "https://api.anthropic.com/v1/messages"
EVERY = 1800.0  # seconds between probes while the credits are off for the balance
HTTP_OK = 200
REVIVED, STILL_LOW, UNKNOWN, SKIPPED = "revived", "still_low", "unknown", "skipped"


def url() -> str:
    """`$TODOIMPL_MESSAGES_URL` (a sandbox's local fake), else the real messages endpoint."""
    return os.environ.get("TODOIMPL_MESSAGES_URL") or URL


def _probe(key: str, transport: batch.Transport) -> str:
    body = {
        "model": batch.model_id("haiku"),
        "max_tokens": 1,
        "messages": [{"role": "user", "content": "hi"}],
    }
    headers = {"x-api-key": key, "anthropic-version": batch.VERSION, "content-type": "application/json"}
    try:
        status, text = transport("POST", url(), headers, json.dumps(body).encode(), batch.TIMEOUT_S)
    except OSError as exc:
        log.info("credits probe failed: %s", type(exc).__name__)
        return UNKNOWN
    if status == HTTP_OK:
        return REVIVED
    if errors.balance_low(text):
        return STILL_LOW
    log.info("credits probe answered %s: %s", status, text[:200].replace(key, "***"))
    return UNKNOWN


def check(transport: batch.Transport | None = None) -> str:
    """Probe once when the board switched the credits off for the balance; turn them on when it pays."""
    found = setting.off()
    if found is None or found[0] != errors.BALANCE_REASON or setting.purchased_usd() > 0:
        return SKIPPED
    key = store.read_key()
    if key is None:
        return SKIPPED
    outcome = _probe(key, transport or batch.TRANSPORT)
    if outcome == REVIVED and not setting.revive(*found):
        return SKIPPED  # kuhy toggled meanwhile: his call stands
    if outcome == REVIVED:
        log.warning("free API credits back on: the balance pays again (off since %s)", time.ctime(found[1]))
    return outcome


class CreditRevive:
    """`start()` runs `check` now on its own thread, then every `every` s; a crash never stops the loop."""

    def __init__(self, *, every: float = EVERY) -> None:
        """Nothing runs until `start()`."""
        self._every = every
        self._stop = threading.Event()

    def tick(self) -> str:
        """Check once; never raises."""
        try:
            return check()
        except Exception:
            log.exception("credits revive check crashed")
            return UNKNOWN

    def _loop(self) -> None:
        while True:
            self.tick()
            if self._stop.wait(self._every):
                return

    def start(self) -> CreditRevive:  # noqa: D102
        threading.Thread(target=self._loop, name="credits-revive", daemon=True).start()
        return self

    def stop(self) -> None:  # noqa: D102
        self._stop.set()
