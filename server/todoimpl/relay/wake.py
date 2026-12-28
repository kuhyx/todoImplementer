"""Wakes the phone's app through kuhy's app-store (DOCS-native-app-relay-wake.md "Notifications").

App-store holds one open stream on `wake/v1` in the relay's database, for all of his apps. Each app has one
node there, its package name with `-` for `.`, written in clear as {id, at, data}; app-store hands a changed
node to that app. The node is a state, not a queue: a phone that was away gets the last one when it is back.

So a correction that takes the place of news the phone may have missed still names that news (`news`), and the
phone makes its sound for news it has not seen (`Push.kt`).
"""

from __future__ import annotations

import secrets
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from rtdb_relay.rtdb import Rtdb

ROOT: Final = "wake/v1"
PACKAGE: Final = "com.kuhy.todo_implementer"
NODE: Final = PACKAGE.replace(".", "-")


class Sender:
    """Writes the app's node; each write is one event."""

    def __init__(self, rtdb: Rtdb) -> None:
        """Write on the connection of `rtdb`, unsealed and inside its namespace when it has one."""
        self._rtdb = rtdb.at(ROOT)
        self._news: str | None = None  # `at` of the last ping that was news

    async def send(self, data: dict[str, str], *, quiet: bool = False) -> None:
        """Send `data` (`pinger.ping`); a `quiet` one only corrects the note. RtdbError on failure."""
        at = data["at"]
        news = await self._last_news() if quiet else at
        self._news = news  # also when the write fails: the next correction then brings the news along
        body = {**data, "quiet": "1" if quiet else "0", "news": news}
        await self._rtdb.put(NODE, {"id": f"{at}-{secrets.token_hex(4)}", "at": int(at), "data": body})

    async def _last_news(self) -> str:
        """Return the last news, also when an earlier server sent it; "" when there was none."""
        if self._news is None:
            node = await self._rtdb.get(NODE)
            data = node.get("data") if isinstance(node, dict) else None
            news = data.get("news") if isinstance(data, dict) else None
            self._news = news if isinstance(news, str) else ""
        return self._news
