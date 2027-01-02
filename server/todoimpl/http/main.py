"""Entry point: `python -m todoimpl.http.main [--host 127.0.0.1] [--port 8786]`."""

from __future__ import annotations

import argparse
import contextlib
import faulthandler
import importlib
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING

from todoimpl import callseen, memory, modelfeed
from todoimpl.board.state import run_root
from todoimpl.relay import worker as relay
from todoimpl.runner import buildlock, disktmp
from todoimpl.sessions import api as sessions_api

from . import buildname, sandboxguard
from .app import DEFAULT_DIST, make_server
from .kept import SHARE
from .late import Late

if TYPE_CHECKING:
    from collections.abc import Sequence

    from .backend import Backend

REPO = Path(__file__).resolve().parents[3]


def git_build_id(repo: Path) -> str:
    """Return `git rev-parse --short HEAD` for repo, or "unknown" when it cannot be read."""
    try:
        done = subprocess.run(  # noqa: S603 - fixed argv
            ["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except OSError, subprocess.SubprocessError:
        return "unknown"
    return done.stdout.strip() or "unknown" if done.returncode == 0 else "unknown"


def git_build_name(repo: Path) -> str:
    """Return the city name of repo's HEAD (`buildname`, by commit count), "unknown" when git cannot say."""
    try:
        done = subprocess.run(  # noqa: S603 - fixed argv
            ["git", "-C", str(repo), "rev-list", "--count", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except OSError, subprocess.SubprocessError:
        return "unknown"
    count = done.stdout.strip()
    return buildname.name(int(count)) if done.returncode == 0 and count.isdigit() else "unknown"


def serve(
    backend: Backend | Late,
    host: str = "127.0.0.1",
    port: int = 8786,
    *,
    dist: Path = DEFAULT_DIST,
    build: str | None = None,
) -> None:
    """Bind and serve until shutdown() is called on the server (or the process is stopped).

    A `Late` backend is loaded once the port is bound.
    """
    build = build or git_build_id(REPO)
    store = run_root() / "kept"  # the last board and usage: the first page after a restart shows at once
    store.mkdir(parents=True, exist_ok=True)
    server = make_server(
        backend,
        host,
        port,
        dist=dist,
        build=build,
        build_name=git_build_name(REPO),
        store=store,
        share=SHARE,
    )
    if isinstance(backend, Late):
        backend.start_loading(server.shutdown)
    threading.Thread(target=server.router.tokens.warm, name="tokens-warm", daemon=True).start()
    relay.start(server.router, build=build, root=run_root(), env=os.environ)  # off unless TODOIMPL_RELAY=1
    try:
        server.serve_forever()
    finally:
        server.server_close()


def load_backend() -> Backend:
    """Wire the real Scheduler, TodoClient, board and usage into one Backend (todoimpl.service)."""
    service = importlib.import_module("todoimpl.service")
    backend: Backend = service.build_backend()
    return backend


def main(argv: Sequence[str] | None = None) -> int:
    """Parse flags, wire the real backend, serve."""
    parser = argparse.ArgumentParser(prog="todoimpl.http.main", description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8786)
    args = parser.parse_args(argv)
    if (why := sandboxguard.refusal()) is not None:
        print(f"todoimpl: refusing to start: {why}", file=sys.stderr)
        return 2
    memory.tune()  # before the first thread: each would bring its own arena
    callseen.CallSeen(run_root()).start()  # what never runs is not ported to Dart
    # `kill -USR2 <pid>` writes every thread's stack to the journal: a busy thread is found without ptrace,
    # which kuhy's PC refuses to non-root (yama ptrace_scope=1), so py-spy cannot attach.
    with contextlib.suppress(OSError, ValueError):  # a closed fd 2 skips it
        faulthandler.register(signal.SIGUSR2, file=2, all_threads=True)  # fd 2: the journal
    disktmp.start_sweeper(disktmp.apply())  # before any child: /tmp is RAM on kuhy's PC (T2653)
    # Open terminals call the build shims this server's code writes: a deploy reaches them now, not at the next
    # session start (38ffe144).
    with contextlib.suppress(OSError):
        buildlock.ensure(buildlock.root())
    # the Sessions list's first request after a restart finds the scan warm (sessions/scanstore.py)
    threading.Thread(target=sessions_api.warm, name="sessions-warm", daemon=True).start()
    modelfeed.start()  # the newest model of each family, off the request path (todoimpl/modelfeed.py)
    backend = Late(load_backend)
    with contextlib.suppress(KeyboardInterrupt):
        serve(backend, args.host, args.port)
    if isinstance(backend.load_failed, ImportError):
        print(f"todoimpl: cannot wire the backend: {backend.load_failed}", file=sys.stderr)
        return 2
    if backend.load_failed is not None:
        raise backend.load_failed
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
