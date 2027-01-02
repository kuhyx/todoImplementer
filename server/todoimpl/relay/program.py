"""Keeps the Dart worker of the relay running (`packages/phone_relay`, `bin/relay_worker.dart`).

Off unless TODOIMPL_RELAY=1 (the systemd unit sets it; tests never do). The program asks this server over
HTTP, as the page does. Without the program the Python worker (`worker.py`) serves, and never both: they have
one name in the database.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from typing import TYPE_CHECKING, Final

from todoimpl.runner.keeper import RETRY_S, Keeper
from todoimpl.version import __version__

from . import worker
from .status import NOTIFY, STATUS, STUCK

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from todoimpl.http.app import AppServer

log = logging.getLogger("todoimpl.relay")
LOOK_S: Final = 1.0  # between two looks whether the Python worker must end
BANNERS: Final = {"relay": STATUS, "notify": NOTIFY, "stuck": STUCK}


class PythonRelay:
    """The Python worker in a thread with its own event loop."""

    def __init__(self, wiring: worker.Wiring) -> None:
        """Serve `wiring` from `start` to `stop`."""
        self._wiring = wiring
        self._over = threading.Event()
        self._thread = threading.Thread(target=lambda: asyncio.run(self._serve()), name="relay", daemon=True)

    def start(self) -> None:
        """Serve in the thread."""
        self._thread.start()

    def stop(self) -> None:
        """End it, and wait: a second worker must not serve beside it."""
        self._over.set()
        self._thread.join()

    async def _serve(self) -> None:
        serving = asyncio.ensure_future(worker.run_forever(self._wiring))
        while not (self._over.is_set() or serving.done()):
            await asyncio.wait([serving], timeout=LOOK_S)
        serving.cancel()
        await asyncio.wait([serving])


class RelayProgram(Keeper):
    """Runs the program for one server, or the worker that `python` makes."""

    package, name = "phone_relay", "relay_worker"

    def __init__(
        self,
        server: AppServer,
        build: str,
        root: Path,
        python: Callable[[], PythonRelay],
        retry: float = RETRY_S,
    ) -> None:
        """`server` is bound: its port and its token go to the program."""
        super().__init__(root, python, retry)
        self._server, self._release = server, {"build": build, "version": __version__}

    def greeting(self) -> str:
        """Say which server to ask. No banner of an earlier run stays."""
        for banner in BANNERS.values():
            banner.ok()
        asked = {"port": self._server.server_address[1], "token": self._server.router.token}
        return json.dumps(asked | self._release) + "\n"

    def tell(self, line: str) -> None:
        """Set or clear a banner of the board."""
        said = json.loads(line)
        banner, cause = BANNERS[said["status"]], said["cause"]
        if cause is None:
            banner.ok()
        else:
            banner.fail(str(cause))


def start(server: AppServer, *, build: str, root: Path, env: Mapping[str, str]) -> RelayProgram | None:
    """Start the worker when TODOIMPL_RELAY=1; None (and nothing touched) otherwise."""
    if env.get("TODOIMPL_RELAY") != "1":
        log.info("relay: off (TODOIMPL_RELAY is not 1)")
        return None
    wiring = worker.Wiring(server.router, build, root)
    program = RelayProgram(server, build, root, lambda: PythonRelay(wiring))
    program.start()
    return program
