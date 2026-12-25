"""FCM pings on board changes (DOCS-native-app-relay-fcm.md "Notifications").

After each board publish the worker compares the old and the new board: a card (or one of his own sessions) that
newly asks him something (category other than `auto`), newly says it is finished, or newly has a failed run or
failed checks, raises one ping. A card that is ready ships by itself (T2060), so it earns none. The ping goes to
every presence/clients/* entry with an `fcm` token and holds counts only (relay-nodes.schema.json ping).
A card counts once it has waited SETTLE_S: a session that rests a moment and goes on by itself is no news. One
that stops waiting takes itself back with a quiet ping, so the phone never shows what is no longer so
(kuhy, 2026-12-25: "when i open it that is not the case").
Failures land on the board banner (NOTIFY).
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import TYPE_CHECKING, Any, Final, Protocol

from rtdb_relay.server import RequestError

from todoimpl import night

from .fcm import BadKeyError, FcmError, UnregisteredError
from .server import CURRENT
from .status import NOTIFY

if TYPE_CHECKING:
    from collections.abc import Callable

    from rtdb_relay.rtdb import Rtdb

log = logging.getLogger("todoimpl.relay")
COALESCE_S: Final = 2.0  # changes this close share one ping
# Of 190 sessions a background task woke over 10 s after their turn ended, 31 woke within 20 s (2026-12-25).
SETTLE_S: Final = 20.0
COUNTERS: Final = ("needs_you", "finished", "failed")
FAILED: Final = frozenset({"run_failed", "checks_failed"})
type Marks = dict[str, set[str]]
DEVICE: Final = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class Sender(Protocol):
    """What the pinger needs from fcm.Sender."""

    def check(self) -> object:
        """Raise BadKeyError when the key is missing or unusable."""

    async def send(self, token: str, data: dict[str, str], *, quiet: bool = False) -> None:
        """Send one data-only message; a `quiet` one only corrects the notification the phone shows."""


def cards(board: object) -> dict[str, dict[str, Any]]:
    """Return the board's cards and his own sessions by id (anything malformed is skipped)."""
    found: dict[str, dict[str, Any]] = {}
    for name in ("tasks", "sessions"):
        items = board.get(name) if isinstance(board, dict) else None
        for item in items if isinstance(items, list) else []:
            if isinstance(item, dict) and isinstance(item.get("id"), str):
                found[f"{name}/{item['id']}"] = item
    return found


def marks(card: dict[str, Any]) -> set[str]:
    """Return which ping counters the card adds to: he waits for one that asks and for one that says it is done."""
    raw = card.get("needs")
    needs: dict[str, Any] = raw if isinstance(raw, dict) else {}
    out: set[str] = set()
    if card.get("column") == "needs_you" and needs.get("category") != "auto":
        # A task has a `status`, one of his own sessions a `kind` (DOCS-term.md, DOCS-term-sessions.md).
        out.add("finished" if "finished" in (card.get("status"), card.get("kind")) else "needs_you")
    if needs.get("kind") in FAILED:
        out.add("failed")
    return out


def marked(board: object) -> Marks:
    """Return the marks of each card that has some."""
    return {cid: found for cid, card in cards(board).items() if (found := marks(card))}


def adds(old: Marks, new: Marks) -> bool:
    """Tell whether some card has a mark in `new` that it lacks in `old`."""
    return any(found - old.get(cid, set()) for cid, found in new.items())


def ping(found: Marks, now_ms: int) -> dict[str, str]:
    """Return the FCM data payload: counts only, all strings (FCM data values are strings)."""
    totals = {name: sum(name in each for each in found.values()) for name in COUNTERS}
    return {"v": "1", **{k: str(v) for k, v in totals.items()}, "at": f"{now_ms:013d}"}


class Pinger:
    """Hooks into Publisher(on_board=...) and answers the notify_test kind."""

    def __init__(self, rtdb: Rtdb, sender: Sender, *, now: Callable[[], float] = time.time) -> None:
        """Ping through `sender` the clients registered in `rtdb`."""
        self._rtdb, self._sender, self._now = rtdb, sender, now
        self._now_marked: Marks = {}
        self._since: dict[tuple[str, str], float] = {}  # when each mark that holds now was first seen
        self._told: Marks | None = None  # what the phone was told; the first board counts as told
        self._pending: asyncio.Task[None] | None = None

    def check(self) -> None:
        """Load the key now, so a missing one shows on the banner before any ping is due."""
        try:
            self._sender.check()
        except BadKeyError as err:
            NOTIFY.fail(str(err))
            log.warning("relay: notifications off: %s", err)
        else:
            NOTIFY.ok()

    async def on_board(self, old: dict[str, Any] | None, new: dict[str, Any]) -> None:
        """Remember what waits; start telling the phone when that is not what it was told."""
        if self._told is None:
            self._told = marked(new if old is None else old)
        self._now_marked, now = marked(new), self._now()
        held = [(cid, mark) for cid, found in self._now_marked.items() for mark in found]
        self._since = {key: self._since.get(key, now) for key in held}
        if self._pending is None and self._now_marked != self._told:
            self._pending = asyncio.create_task(self._later())

    async def idle(self) -> None:
        """Wait for a scheduled ping to go out."""
        if self._pending is not None:
            await self._pending

    async def _later(self) -> None:
        """Look every COALESCE_S until the phone was told all that waits."""
        while self._now_marked != self._told:
            await asyncio.sleep(COALESCE_S)
            await asyncio.sleep(night.to_morning())  # a night change pings once, at 05:55 (DOCS-phone.md)
            try:
                await self._tell()
            except Exception as exc:  # noqa: BLE001 - a background ping must never kill the publisher
                NOTIFY.fail(str(exc) or type(exc).__name__)
                log.warning("relay: ping failed: %s", exc)
        self._pending = None

    def _settled(self) -> Marks:
        """Return what waits by now: marks the phone knows, and new ones that held for SETTLE_S."""
        told, now = self._told or {}, self._now()
        out = {
            cid: {m for m in found if m in told.get(cid, set()) or now - self._since[cid, m] >= SETTLE_S}
            for cid, found in self._now_marked.items()
        }
        return {cid: found for cid, found in out.items() if found}

    async def _tell(self) -> None:
        """Ping when a mark settled, quietly when some only went; else nothing yet."""
        told, settled = self._told or {}, self._settled()
        if settled == told:
            return
        self._told = settled
        await self.broadcast(quiet=not adds(told, settled))

    def _payload(self) -> dict[str, str]:
        return ping(self._told or {}, int(self._now() * 1000))

    async def broadcast(self, *, quiet: bool = False) -> None:
        """Ping every client that has a token; a refusal shows on the banner, a sent ping clears it."""
        clients = await self._rtdb.get("presence/clients")
        entries = clients.values() if isinstance(clients, dict) else []
        tokens = [c["fcm"] for c in entries if isinstance(c, dict) and isinstance(c.get("fcm"), str)]
        data, failure = self._payload(), None
        for token in tokens:
            try:
                await self._sender.send(token, data, quiet=quiet)
            except UnregisteredError as err:
                log.info("relay: a device token is gone: %s", err)
            except FcmError as err:
                failure = str(err)
        if failure is not None:
            NOTIFY.fail(failure)
        elif tokens:
            NOTIFY.ok()
        log.info("relay: %s %d device(s)", "corrected" if quiet else "pinged", len(tokens))

    async def notify_test(self, body: dict[str, Any]) -> dict[str, Any]:
        """Answer the notify_test kind: one ping with the current counts to the asking device only."""
        del body
        dev = str(CURRENT.get()["dev"])
        node = await self._rtdb.get(f"presence/clients/{dev}") if DEVICE.match(dev) else None
        token = node.get("fcm") if isinstance(node, dict) else None
        if not isinstance(token, str):
            raise RequestError(code="not_found", message="this device has no notification token")
        try:
            await self._sender.send(token, self._payload())
        except BadKeyError as err:
            NOTIFY.fail(str(err))
            raise RequestError(code="disabled", message=str(err)) from None
        except UnregisteredError as err:
            raise RequestError(code="not_found", message=str(err)) from None
        except FcmError as err:
            NOTIFY.fail(str(err))
            raise RequestError(code="upstream_unavailable", message=str(err), retry=True) from None
        NOTIFY.ok()
        return {}
