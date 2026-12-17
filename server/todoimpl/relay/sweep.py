"""Old requests leave the database: at each start of the worker, then every 10 minutes.

A request this worker answered goes once its rid is an hour old; any other request at 24 h.

Nothing else ever deleted a request, and the phone asks for every card's details (T2603 prefetch), so
`requests/` grew to 19,492 rids in a month. On 2026-12-16 at 11:01 it grew past what RTDB will send in one
read: the worker's stream on it was cancelled ("stream requests cancelled by the server"), every phone
request went unanswered and no card's details loaded (kuhy, 2026-12-17). A rid is a ULID, so its age is in
its name: a shallow read lists them (it still works when the full read is refused), and the old ones go in
batches. server.py already answers a request sent over 24 h ago `expired`, so none of them can still be
needed; a late outbox send under an old rid that loses its result is resent by the outbox and answered
from the done-log.

The 24 h rule alone was not enough: with the app open the phone sent 410 requests in one hour
(2026-12-17), about 25 kB each, so a busy day could near the size that broke the stream. An answered
request is spent once the phone has read its result (its patience is 15 s, or it waits on the stream);
`answered` asks the done-log, which keeps the last 1024 reads in memory, so after a restart those wait
for the 24 h rule.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Final

from rtdb_relay.lease import valid_rid

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from rtdb_relay.rtdb import Rtdb

log = logging.getLogger("todoimpl.relay")
KEEP_S: Final = 24 * 3600.0
ANSWERED_KEEP_S: Final = 3600.0
EVERY_S: Final = 600.0
BATCH: Final = 500  # rids per PATCH: one small body each
_B32: Final = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def ulid_ms(rid: str) -> int:
    """The unix ms a ULID was made at (its first 10 characters)."""
    out = 0
    for char in rid[:10]:
        out = out * 32 + _B32.index(char)
    return out


def _never(rid: str) -> bool:
    del rid
    return False


async def sweep(rtdb: Rtdb, now: float, answered: Callable[[str], bool] = _never) -> int:
    """Delete each request older than KEEP_S, or answered and older than ANSWERED_KEEP_S; return how many went."""
    listing = await rtdb.get("requests", params={"shallow": "true"})
    if not isinstance(listing, dict):
        return 0
    cut, spent = int((now - KEEP_S) * 1000), int((now - ANSWERED_KEEP_S) * 1000)
    old = sorted(
        rid
        for rid in listing
        if valid_rid(rid) and (ulid_ms(rid) < cut or (ulid_ms(rid) < spent and answered(rid)))
    )
    for start in range(0, len(old), BATCH):
        await rtdb.patch("requests", dict.fromkeys(old[start : start + BATCH]))
    if old:
        log.info("relay: swept %d old requests", len(old))
    return len(old)


class Sweeper:
    """Sweeps every EVERY_S until cancelled (the worker sweeps once itself before it streams)."""

    def __init__(
        self,
        rtdb: Rtdb,
        *,
        answered: Callable[[str], bool] = _never,
        now: Callable[[], float] = time.time,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        """Sweep `rtdb`; tests pass the clock and the sleep."""
        self._rtdb, self._now, self._sleep, self._answered = rtdb, now, sleep, answered

    async def run(self) -> None:
        """Sleep, sweep, again."""
        while True:
            await self._sleep(EVERY_S)
            await sweep(self._rtdb, self._now(), self._answered)
