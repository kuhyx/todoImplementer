"""The request server: todoImplementer's guards on top of rtdb_relay's (DOCS-native-app-relay.md).

rtdb_relay already refuses unknown kinds (guard 1) and unsealed requests (guard 3). This adds, before a
handler runs: the schema check (2), replay and expiry (5), the write rate cap (6), the size cap (7), and the
lanes: write kinds one at a time, read kinds up to four at once. The opened request is put in CURRENT for the
handlers that need more than the body (the asking device). Every RESCAN_S the mirrored `requests` node is
dispatched again, so a result PUT that RTDB refused is written again while the stream stays up (T2610); the
done-log answers that rid without running it twice, also after a restart (T2611).
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import json
import logging
import time
from collections import deque
from typing import TYPE_CHECKING, Any, Final

from rtdb_relay import mirror, sse
from rtdb_relay.server import RequestServer, failure

from todoimpl.http import newtask

from . import envelope, kinds, packs
from .donelog import DoneLog

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from rtdb_relay.lease import Lease
    from rtdb_relay.rtdb import Rtdb
    from rtdb_relay.server import Handler

CURRENT: Final[contextvars.ContextVar[dict[str, Any]]] = contextvars.ContextVar("relay_request")
MAX_REQ: Final = 256 * 1024
MAX_AGE_MS: Final = 24 * 3600 * 1000
WRITES_PER_MIN: Final = 30
READ_LANES: Final = 4
RESCAN_S: Final = 60.0
SLOW_MS: Final = 5000  # a request on its way for longer is logged (kuhy, 2026-12-29: 7fedabfb-4)

log = logging.getLogger("todoimpl.relay")


class RelayServer(RequestServer):
    """RequestServer plus the board's guards and lanes; `lanes` reports what runs (worker presence)."""

    def __init__(
        self,
        rtdb: Rtdb,
        worker: str,
        handlers: Mapping[str, Handler],
        now: Callable[[], float] = time.time,
        *,
        done: Path | None = None,
    ) -> None:
        """Serve `handlers` (keyed by the allowlist) as `worker`; write-kind results are logged at `done`."""
        super().__init__(rtdb, worker, handlers, now)
        self._clock = now
        self._act = asyncio.Lock()
        self._read = asyncio.Semaphore(READ_LANES)
        self._writes: deque[float] = deque()
        self._done = DoneLog(done)
        self.tree: dict[str, Any] = {}
        self.act: str | None = None
        self.reads = 0

    def refuse(self, kind: str, req: dict[str, Any]) -> dict[str, Any] | None:
        """Return the failed result for a request a guard stops, or None to run it."""
        cap = newtask.MAX_BODY if kind in newtask.BIG_KINDS else MAX_REQ  # inline images (T2322)
        if len(json.dumps(req, separators=(",", ":"))) > cap:
            return failure(kind, "bad_request", f"request over {cap // 1024} KB")
        if (why := envelope.problem(req)) is not None:
            return failure(kind, "bad_request", why)
        now = self._clock()
        if now * 1000 - req["sent_at"] > MAX_AGE_MS:
            return failure(kind, "expired", "request is older than 24 h")
        if kinds.lane_of(kind) == "act":
            while self._writes and self._writes[0] <= now - 60:
                self._writes.popleft()
            if len(self._writes) >= WRITES_PER_MIN:
                return failure(kind, "rate_limited", "over 30 write requests in a minute", retry=True)
            self._writes.append(now)
        return None

    def answered(self, rid: str) -> bool:
        """Whether this worker answered `rid` (reads: the last 1024 in memory; writes: the file too)."""
        return self._done.get(rid) is not None

    async def _run(self, lease: Lease, kind: str, req: dict[str, Any]) -> dict[str, Any]:
        if (seen := self._done.get(lease.rid)) is not None:  # guard 5: a replayed rid gets its old answer
            return seen
        req = envelope.normalized(req)
        if (refused := self.refuse(kind, req)) is not None:
            return self._remember(lease.rid, kind, refused)
        # the database's clock against the phone's: the app's step 'Sending the request'
        if (took := req.get("created", 0) - req["sent_at"]) > SLOW_MS:
            log.warning("relay: %s took %.1f s from the phone to the database", kind, took / 1000)
        token = CURRENT.set(req)
        try:
            if kinds.lane_of(kind) == "act":
                async with self._act:
                    self.act = lease.rid
                    try:
                        result = await super()._run(lease, kind, req)
                    finally:
                        self.act = None
            else:
                async with self._read:
                    self.reads += 1
                    try:
                        result = await super()._run(lease, kind, req)
                    finally:
                        self.reads -= 1
                if req.get("z") == 1:  # the app can read it: a card's 321 KB is 79 KB (battery, 2026-12-24)
                    result = await asyncio.to_thread(packs.answer, result)
        finally:
            CURRENT.reset(token)
        return self._remember(lease.rid, kind, result)

    def _remember(self, rid: str, kind: str, result: dict[str, Any]) -> dict[str, Any]:
        return self._done.add(rid, result, durable=kinds.lane_of(kind) == "act")

    async def run(self) -> None:
        """Watch `requests` (raw, so sealing is checked) and dispatch it again every RESCAN_S."""
        rescan = asyncio.create_task(self._rescan())
        try:
            async for event in sse.listen(self._raw, "requests"):
                self.tree = mirror.apply(self.tree, event)
                self.dispatch(self.tree)
        finally:
            rescan.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await rescan

    async def _rescan(self) -> None:
        while True:
            await asyncio.sleep(RESCAN_S)
            self.dispatch(self.tree)
