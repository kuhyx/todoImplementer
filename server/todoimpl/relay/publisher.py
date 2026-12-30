"""Sealed nodes of {board,usage,sessions,merges}, each exactly its GET body, and their rev, in one write.

The worker reads each node from the Router on its own interval and writes it only when its content tag changed
(`http/pack.py`): an answer that stayed the same is not even decoded. The interval is short while a phone is
looking (`touch`: it sent a request, as the app does when it starts); with none looking only the board, which the
notifications come from, is read often, for the app asks for all of them when it starts (`refresh_all`). A
client streams the clear `rev` counters and reads what a move changed (`packs.py`). After a board write the
`on_board` seam sees the old and the new board (the pinger hooks in there, DOCS-native-app-relay-wake.md
"Notifications").
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Any, Final

from todoimpl.http.pack import content_tag, tag_of

from . import bridge
from .layout import META, NODES
from .packs import Packs
from .status import STUCK

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping

    from rtdb_relay.rtdb import Rtdb

    from todoimpl.http.reply import Reply

    type Source = Callable[[], Reply]
    type OnBoard = Callable[[dict[str, Any] | None, dict[str, Any]], Awaitable[None]]

log = logging.getLogger("todoimpl.relay")
INTERVALS: Final = {"board": 1.0, "usage": 10.0, "sessions": 5.0, "merges": 10.0}
# With no phone or page open, over half of the server's CPU built nodes nobody read (kuhy, 2026-12-23).
IDLE_INTERVALS: Final = {"board": 4.0, "usage": 600.0, "sessions": 600.0, "merges": 600.0}
WATCHED_S: Final = 600.0  # a phone counts as looking this long after its last request
TICK: Final = 0.25  # no node is written more often than this
STUCK_S: Final = 60.0  # a node nobody could read for this long is on the board's banner


class Publisher:
    """Keeps the nodes equal to what the Router answers."""

    def __init__(
        self,
        rtdb: Rtdb,
        sources: Mapping[str, Source],
        *,
        on_board: OnBoard | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Publish the nodes of `sources` (a subset of NODES) through `rtdb`."""
        self._rtdb, self._sources, self._on_board = rtdb, sources, on_board
        self._sleep, self._clock = sleep, clock
        self._tags: dict[str, str] = {}
        self._board: dict[str, Any] | None = None
        self.rev = dict.fromkeys(NODES, 0)
        self._packs = {name: Packs(name) for name in NODES}
        self._lock = asyncio.Lock()
        self._touched: float | None = None
        self._failing: dict[str, float] = {}  # node -> since when it cannot be read

    def touch(self) -> None:
        """Note a phone's request: every node is on its short interval for the next WATCHED_S."""
        self._touched = self._clock()

    async def start(self) -> None:
        """Write meta and carry on from the counters already in the tree (a restart never moves rev back)."""
        current = await self._rtdb.get("rev")
        if isinstance(current, dict):
            for name in NODES:
                value = current.get(name)
                if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                    self.rev[name] = value
        for name in self._sources:
            await self._packs[name].load(self._rtdb, self.rev[name])
        await self._rtdb.put("meta", META)

    async def publish(self, name: str) -> bool:
        """Write node `name` when it changed; True when it was written."""
        try:
            reply = await asyncio.to_thread(self._sources[name])
            tag = tag_of(reply) or content_tag(reply.body)
            if self._tags.get(name) == tag:
                self._reads(name)
                return False
            value = await asyncio.to_thread(bridge.data_of, reply, bridge.MAX_NODE)
        except Exception as exc:  # noqa: BLE001 - one failing source must not stop the others
            log.warning("relay: cannot read %s: %s", name, exc)
            self._stuck(name, exc)
            return False
        self._reads(name)
        async with self._lock:
            if self._tags.get(name) == tag:  # a refresh that came in meanwhile wrote it
                return False
            rev = self.rev[name] + 1
            step = await asyncio.to_thread(self._packs[name].step, value, rev)
            if step is not None:
                writes, after = step
                # One PATCH: a phone never sees a rev whose nodes are not there yet.
                await self._rtdb.patch("", {**writes, f"rev/{name}": rev})
                self.rev[name], self._packs[name] = rev, after
            self._tags[name] = tag
        # After a restart the pinger gets its first board, changed or not.
        if name == "board" and (step is not None or self._board is None):
            previous, self._board = self._board, value
            if self._on_board is not None:
                await self._on_board(previous, value)
        return step is not None

    def _stuck(self, name: str, exc: Exception) -> None:
        """Put a node that fails for STUCK_S on the banner: the phone keeps its old copy and shows no error.

        1d81e680-0: the sessions list was over the limit for 17 hours, so a tap on a newer session did nothing.
        """
        now = self._clock()
        if now - self._failing.setdefault(name, now) >= STUCK_S:
            STUCK.fail(f"{name}: {exc}")

    def _reads(self, name: str) -> None:
        self._failing.pop(name, None)
        if not self._failing:  # also after a restart of the worker, whose new publisher saw no failure
            STUCK.ok()

    async def refresh_all(self) -> None:
        """Read every node now and write the changed ones (the `snapshot_refresh` kind: pull to refresh, app start)."""
        for name in self._sources:
            await self.publish(name)

    def _intervals(self, now: float) -> Mapping[str, float]:
        looking = self._touched is not None and now - self._touched < WATCHED_S
        return INTERVALS if looking else IDLE_INTERVALS

    async def run(self) -> None:
        """Poll each node on its interval until cancelled; the first round publishes them all."""
        read: dict[str, float] = {}
        while True:
            now = self._clock()
            every = self._intervals(now)
            for name in self._sources:
                if name not in read or now - read[name] >= every.get(name, 1.0):
                    await self.publish(name)
                    read[name] = now
            await self._sleep(TICK)
