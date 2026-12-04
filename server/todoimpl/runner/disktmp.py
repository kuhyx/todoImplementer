"""Every temp file the board's work writes goes to disk, never to /tmp: kuhy's /tmp is RAM (T2653).

2026-12-04: kuhy's PC froze (load 232, memory pressure 80 %) and he had to restart it: the 30 GB tmpfs /tmp
held 20 GB, mostly `flutter_tools.*` dirs of board `flutter test` runs and board turns' scratch. kuhy's own
claude gets `TMPDIR=/var/disktmp` (a 63 GB disk, cleaned after 10 days by tmpfiles.d) from his user settings,
but board turns run with `--setting-sources project` and the service sets no TMPDIR, so everything the board
started wrote to RAM. The server now sets TMPDIR at start, before any child: turns, `run_job` units and
checks inherit it (claude.turn_env copies the server env), gate and deploy units get it through UNIT_ENV.

On disk the leftovers still pile up (20 GB in 8.5 h; tmpfiles.d keeps /var/disktmp 10 days): a killed
`flutter test` never removes its `flutter_tools.*` dir. `start_sweeper` removes those untouched for `STALE` s.
"""

from __future__ import annotations

import os
import shutil
import threading
import time
from pathlib import Path

DISK = Path("/var/disktmp")
VAR = "TODOIMPL_TMPDIR"  # another disk dir; empty = keep the inherited TMPDIR
LEFTOVERS = ("flutter_tools.*",)  # a live run touches its dir; flutter removes it when a run ends
STALE = 6 * 3600.0
EVERY = 1800.0


def target(env: dict[str, str] | os._Environ[str] | None = None) -> Path | None:
    """Return the dir TMPDIR should be: `$TODOIMPL_TMPDIR`, else /var/disktmp; None when unusable."""
    src = os.environ if env is None else env
    given = src.get(VAR)
    if given == "":
        return None
    path = Path(given) if given else DISK
    return path if path.is_dir() and os.access(path, os.W_OK | os.X_OK) else None


def apply(env: dict[str, str] | os._Environ[str] | None = None) -> str | None:
    """Point TMPDIR of `env` (the process env by default) at the disk dir; return it, None when unchanged."""
    dest = os.environ if env is None else env
    path = target(dest)
    if path is None:
        return None
    dest["TMPDIR"] = str(path)
    if env is None:
        import tempfile  # noqa: PLC0415 - only the live process caches a temp dir

        tempfile.tempdir = None  # gettempdir() reads TMPDIR again
    return str(path)


def sweep(root: Path, now: float | None = None) -> int:
    """Remove the `LEFTOVERS` dirs under `root` untouched for `STALE` s; return how many went."""
    cutoff = (time.time() if now is None else now) - STALE
    gone = 0
    for pattern in LEFTOVERS:
        for path in root.glob(pattern):
            try:
                old = path.is_dir() and not path.is_symlink() and path.stat().st_mtime < cutoff
            except OSError:
                continue
            if old:
                shutil.rmtree(path, ignore_errors=True)
                gone += 1
    return gone


def start_sweeper(root: str | None) -> None:
    """Sweep `root` now and every `EVERY` s in a daemon thread; nothing when `apply` changed nothing."""
    if root is None:
        return

    def loop() -> None:
        while True:
            sweep(Path(root))
            time.sleep(EVERY)

    threading.Thread(target=loop, name="disktmp-sweep", daemon=True).start()
