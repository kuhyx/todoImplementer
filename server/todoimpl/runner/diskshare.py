"""One card's search through many files leaves the disk to the builds (d2c43923).

`grep` in a Claude session reads with 15 threads: over the 26 GB of session logs it took 2 to 3 GB per
second. A small read of a build then took 4 to 10 ms and not 0.1 to 0.3, and an APK build of 50 s took 69 s
with the CPU idle (2026-12-27). The lowest disk priority, the idle class and the weight of the group changed
little; a limit on the bytes did: 0.5 to 1.0 ms at `LIMIT`, and no better at half of it.

`DiskShare.look()` runs with each look of the hold ceiling. Every group of the board's slice (a card's
session, its units) may read `LIMIT` from the disk; those a held build runs in have no limit. Reads only: a
write that has to wait can hold the journal of the file system, and then every program waits. The board
writes the kernel's files itself: a systemd that started before it was given the disk controller drops
`IOReadBandwidthMax=` without a word. After its next start it sets the same limit
(`deploy/tmux-spawn-.scope.d`), which also keeps the controller on.

What a search read stays in memory and counts for the board's slice: 16 GB in 45 s filled it to its 18 GB,
and the builds had to free memory and swap while the PC had 10 GB left. So a group without a held build keeps
`KEEP` of it. In a test beside a search, builds took 47 to 49 s so, and 52 to 55 s once the slice was full.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path

PROC = Path("/proc")
BLOCK = Path("/sys/dev/block")
MANAGER = "/sys/fs/cgroup/user.slice/user-{uid}.slice/user@{uid}.service"
SLICE = "todoimpl.slice"
LIMIT = 400_000_000  # bytes per second
KEEP = 1 << 30  # bytes of files a group without a build keeps in memory
CONTROL = "cgroup.subtree_control"


def disk_of(path: Path) -> str | None:
    """Return the `major:minor` of the whole disk that holds `path`, None when it is on no single disk."""
    device = path.stat().st_dev
    block = BLOCK / f"{os.major(device)}:{os.minor(device)}"
    if not block.exists():
        return None
    folder = block.resolve()
    if (folder / "partition").exists():
        folder = folder.parent
    return (folder / "dev").read_text(encoding="utf-8").strip()


def group_of(pid: int) -> str | None:
    """Return the name of the group below the board's slice that a process runs in."""
    try:
        names = (PROC / str(pid) / "cgroup").read_text(encoding="utf-8").strip().split("/")
    except OSError:  # the process is gone
        return None
    below = names[names.index(SLICE) + 1 :] if SLICE in names else []
    return below[0] if below else None


class DiskShare:
    """Keeps the read limits up to date; it only writes what changed."""

    def __init__(self, root: Path, folder: Path | None = None) -> None:
        """`root`: a path on the disk the builds use; `folder`: the group of the board's slice."""
        self.folder = folder or Path(MANAGER.format(uid=os.getuid())) / SLICE
        self.disk = disk_of(root)
        self._set: dict[str, str] = {}  # group -> the limit it has

    def look(self, builds: Iterable[int]) -> None:
        """Limit every group but those of the held builds (all their pids: a build may start its own unit)."""
        if self.disk is None or not self._ready():
            return
        free = {group_of(pid) for pid in builds}
        found = {path.name for path in self.folder.iterdir() if path.is_dir()}
        self._set = {name: limit for name, limit in self._set.items() if name in found}
        for name in found:
            limit = "max" if name in free else str(LIMIT)
            if self._set.get(name) == limit:
                continue
            try:
                (self.folder / name / "io.max").write_text(f"{self.disk} rbps={limit}\n", encoding="utf-8")
            except OSError:  # the group is gone
                continue
            self._set[name] = limit
        for name in found - free:
            self._trim(self.folder / name)

    @staticmethod
    def _trim(group: Path) -> None:
        """Drop the files a group holds in memory beyond `KEEP`; its own data stays (`swappiness=0`)."""
        try:
            stat = dict(
                line.split() for line in (group / "memory.stat").read_text(encoding="utf-8").splitlines()
            )
            # Not its `file`: that counts shared memory too, which cannot be dropped.
            more = int(stat.get("active_file", 0)) + int(stat.get("inactive_file", 0)) - KEEP
            if more > 0:
                (group / "memory.reclaim").write_text(f"{more} swappiness=0", encoding="utf-8")
        except OSError:  # the group is gone, or the kernel found less to drop
            return

    def _ready(self) -> bool:
        """Turn the disk controller on for the groups; False on a PC where the board may not."""
        control = self.folder / CONTROL
        try:
            if "io" not in control.read_text(encoding="utf-8").split():
                self._set.clear()  # the limits went with the controller
                control.write_text("+io", encoding="utf-8")
        except OSError:
            return False
        return True
