"""Every temp file the board's work writes goes to disk, never to /tmp: kuhy's /tmp is RAM (T2653).

2026-12-04: kuhy's PC froze (load 232, memory pressure 80 %) and he had to restart it: the 30 GB tmpfs /tmp
held 20 GB, mostly `flutter_tools.*` dirs of board `flutter test` runs and board turns' scratch. kuhy's own
claude gets `TMPDIR=/var/disktmp` (a 63 GB disk, cleaned after 10 days by tmpfiles.d) from his user settings,
but board turns run with `--setting-sources project` and the service sets no TMPDIR, so everything the board
started wrote to RAM. The server now sets TMPDIR at start, before any child: turns and
checks inherit it (claude.turn_env copies the server env), gate and deploy units get it through UNIT_ENV.

On disk the leftovers still pile up (20 GB in 8.5 h; tmpfiles.d keeps /var/disktmp 10 days): a killed
`flutter test` never removes its `flutter_tools.*` dir. The sweep removes them every `EVERY` s. It is in Dart
(`packages/board`, `watch/leftovers.dart`); `Sweeper` is the way back.

2026-12-07: the 63 GB disk filled up anyway (95 dirs, 51 GB; tests failed with "No space left on device").
Board runs left about 10 GB an hour, and a 6 h window holds more than the disk. Most of the dirs were dead
within minutes: of 30 dirs, 2 were in use. So a dir now goes once nothing in it was written for `GRACE` s and
no process names it (cmdline, cwd, open file or mapped file). The flutter tool itself never names its dir,
but its compiler (`frontend_server --output-dill <dir>/...`) and each `flutter_tester` do; `GRACE` covers the
gap between them. A dir untouched for `STALE` s goes even while a (hung) process still names it.

2026-12-29: the drive itself slowed down after such runs wrote 80 GB and more in half an hour, so a plain
`flutter test` now gets a small dir of its own in RAM (buildlock_ram.sh, d2c43923). The build wrapper removes it, and
`sweep_ram` does that for a killed run: at once, since the dir's name says which process it belongs to.
"""

from __future__ import annotations

import os
import re
import shutil
import threading
import time
from pathlib import Path

DISK = Path("/var/disktmp")
VAR = "TODOIMPL_TMPDIR"  # another disk dir; empty = keep the inherited TMPDIR
LEFTOVERS = ("flutter_tools.*",)  # a live run touches its dir; flutter removes it when a run ends
STALE = 6 * 3600.0
GRACE = 900.0  # a dir written to this recently may be between two of its run's processes
EVERY = 300.0
PROC = Path("/proc")
RAM = Path("/dev/shm")  # noqa: S108 - buildlock_ram.sh makes its dirs there
RAM_DIRS = ("todoimpl-test.*",)  # todoimpl-test.<pid of the run>.<random>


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


def _newest(path: Path) -> float:
    """Return the newest mtime of `path` and everything under it (a flutter dir holds a few dozen files)."""
    newest = path.stat().st_mtime
    for top, dirs, names in os.walk(path):
        for name in (*dirs, *names):
            try:
                newest = max(newest, (Path(top) / name).lstat().st_mtime)
            except OSError:
                continue
    return newest


def _refs(pid: Path) -> list[str]:
    """Return every path one process names: its cmdline, cwd, open files and mapped files."""
    out = [(pid / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")]
    out.append(str((pid / "cwd").readlink()))
    for fd in (pid / "fd").iterdir():
        try:
            out.append(str(fd.readlink()))
        except OSError:
            continue
    out.append((pid / "maps").read_text(errors="replace"))
    return out


def in_use(root: Path, proc: Path = PROC, patterns: tuple[str, ...] = LEFTOVERS) -> set[str]:
    """Return the names of the `patterns` dirs under `root` that a running process names."""
    prefixes = "|".join(re.escape(p.removesuffix("*")) for p in patterns)
    found = re.compile(re.escape(str(root)) + rf"/((?:{prefixes})[^/\s\0]*)")
    names: set[str] = set()
    for pid in proc.iterdir():
        if not pid.name.isdigit():
            continue
        try:
            refs = _refs(pid)
        except OSError:  # gone, or not ours to read
            continue
        for ref in refs:
            names.update(found.findall(ref))
    return names


def sweep(root: Path, now: float | None = None, proc: Path = PROC) -> int:
    """Remove the dead `LEFTOVERS` dirs under `root` (see the module doc); return how many went."""
    now = time.time() if now is None else now
    aged: list[tuple[Path, float]] = []
    for pattern in LEFTOVERS:
        for path in root.glob(pattern):
            try:
                if path.is_dir() and not path.is_symlink() and (age := now - _newest(path)) > GRACE:
                    aged.append((path, age))
            except OSError:
                continue
    users = in_use(root, proc) if any(age <= STALE for _, age in aged) else set()
    gone = 0
    for path, age in aged:
        if age > STALE or path.name not in users:
            shutil.rmtree(path, ignore_errors=True)
            gone += 1
    return gone


def sweep_ram(root: Path = RAM, proc: Path = PROC) -> int:
    """Remove the `RAM_DIRS` under `root` whose run is gone and that no process names; return how many went."""
    dead = [
        path
        for path in root.glob(RAM_DIRS[0])
        if path.is_dir() and not path.is_symlink() and not (proc / path.name.split(".")[1]).exists()
    ]
    users = in_use(root, proc, RAM_DIRS) if dead else set()
    gone = [path for path in dead if path.name not in users]
    for path in gone:
        shutil.rmtree(path, ignore_errors=True)
    return len(gone)


class Sweeper:
    """The way back of the Dart sweep: sweeps now and every `EVERY` s until `stop`."""

    def __init__(self, ram: Path = RAM, every: float = EVERY) -> None:
        """Nothing goes before `start`."""
        self._ram, self._every = ram, every
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="disktmp-sweep", daemon=True)

    def start(self) -> None:
        """Begin in a thread of its own."""
        self._thread.start()

    def stop(self) -> None:
        """End, and wait for the end."""
        self._stop.set()
        self._thread.join()

    def _loop(self) -> None:
        while not self._stop.is_set():
            if (root := target()) is not None:
                sweep(root)
            sweep_ram(self._ram)
            self._stop.wait(self._every)
