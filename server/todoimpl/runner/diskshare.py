"""One card's search through many files leaves the disk to the builds (d2c43923).

`grep` in a Claude session reads with 15 threads: over the 26 GB of session logs it took 2 to 3 GB per
second. A small read of a build then took 4 to 10 ms and not 0.1 to 0.3, and an APK build of 50 s took 69 s
with the CPU idle (2026-12-27). The lowest disk priority, the idle class and the weight of the group changed
little; a limit on the bytes did: 0.5 to 1.0 ms at `LIMIT`, and no better at half of it.

A walk over many files (`find`, `du`) stays far below that and still fills the disk: 17,000 reads of 4 KB per
second. A build's small read took 1.6 to 2.5 ms beside one, 0.6 ms with `READS` as the limit, and 0.5 to 0.9 ms
with no walk. A search in big files makes about 3,000 reads per second at `LIMIT`, so it does not notice.

`DiskShare.look()` runs with each look of the hold ceiling. Every group of the board's slice (a card's
session, its units) may read `LIMIT` from the disk, in `READS` reads; those a held build runs in have no limit.
A walk beside a build of its own card moves to a group that always has the limit (`walks`). Reads only: a
write that has to wait can hold the journal of the file system, and then every program waits. The board
writes the kernel's files itself: a systemd that started before it was given the disk controller drops
`IOReadBandwidthMax=` and `IOReadIOPSMax=` without a word. After its next start it sets the same limit
(`deploy/tmux-spawn-.scope.d`), which also keeps the controller on.

What a search read stays in memory and counts for the board's slice: 16 GB in 45 s filled it to its 18 GB,
and the builds had to free memory and swap while the PC had 10 GB left. So the groups of the searches and the
walks keep `KEEP` of it. In a test beside a search, builds took 47 to 49 s so, and 52 to 55 s once the slice
was full. Another group without a held build gives files back only while the slice has less than `ROOM` left
under its cap, and only what is missing. Until 2026-12-30 each went down to `KEEP` every 2 s: 300 GB in 3
hours, with 4 to 7 GB of memory free. That took the tools' own files too (Gradle, Flutter, Python), so each
build read them from the disk again: 1 % of Gradle's was left 4 minutes after a build, and the last call of a
release took 72 to 140 s, not 14 to 30.
An SSD that gets too hot slows itself down: on this PC, at the same 45 MB/s, a write took 1 to 4 ms up to 68 degrees, 10 at
70 and 104 at 72 (three days to 2027-01-02). 42 of 57 builds that waited for the disk past 60 s ran while it was at 70 or
more, and busy. So from `HOT` on, a card without a build reads at most `COOLING`, until the SSD is under `COOL` again.

A file that a program has mapped is in use and stays: a language model of 3.3 GB was dropped every 2 s and read
from the disk again as often, for as long as its server ran.
"""

from __future__ import annotations

import contextlib
import os
from collections.abc import Iterable
from pathlib import Path

from .search import GROUP as SEARCH
from .walks import BEHIND, GROUP, SLICE, Walks, group_of

BLOCK = Path("/sys/dev/block")
MANAGER = "/sys/fs/cgroup/user.slice/user-{uid}.slice/user@{uid}.service"
LIMIT = 400_000_000  # bytes per second
READS = 10_000  # reads per second
CAPPED, FREE = f"rbps={LIMIT} riops={READS}", "rbps=max riops=max"
COOLING = "rbps=100000000 riops=2500"  # a card without a build, while the disk is hot
HOT, COOL = 70.0, 69.0  # degrees C: hot from here on, and until it is under this (with nothing to do it has 67 to 69)
SEARCHES = "rbps=50000000 riops=2000"  # all wide searches together (`search`)
WEIGHT = "1"  # of 1 to 1000; a card has 100
KEEP = 1 << 30  # bytes of files a group without a build keeps in memory at least
ROOM = (
    4 << 30
)  # bytes the board's slice keeps free under its cap: one big build, or 10 s of a search at `LIMIT`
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


class Heat:
    """Says whether the disk is so hot that it slows itself down; never for a disk that names no temperature."""

    def __init__(self, disk: str | None) -> None:
        """`disk`: its `major:minor`."""
        above = None if disk is None else (BLOCK / disk).resolve().parent  # the NVMe drive, above its one disk
        self._sensor = None if above is None else next(iter(sorted(above.glob("hwmon*/temp1_input"))), None)
        self._hot = False

    def hot(self) -> bool:
        """Read the sensor: hot from `HOT` on, until it is under `COOL`."""
        if self._sensor is None:
            return False
        try:
            degrees = int(self._sensor.read_text(encoding="utf-8")) / 1000
        except OSError, ValueError:
            degrees = 0.0  # the drive does not answer: no reason to hold anything back
        self._hot = degrees >= (COOL if self._hot else HOT)
        return self._hot


class DiskShare:
    """Keeps the read limits up to date; it only writes what changed."""

    def __init__(self, root: Path, folder: Path | None = None) -> None:
        """`root`: a path on the disk the builds use; `folder`: the group of the board's slice."""
        self.folder = folder or Path(MANAGER.format(uid=os.getuid())) / SLICE
        self.disk = disk_of(root)
        self._heat = Heat(self.disk)
        self._set: dict[str, str] = {}  # group -> the limit it has
        self._walks = Walks(self.folder)

    def look(self, builds: Iterable[int]) -> None:
        """Limit every group but those of the held builds (all their pids: a build may start its own unit)."""
        if self.disk is None or not self._ready():
            return
        pids = set(builds)
        self._walks.look(pids)
        free = {group_of(pid) for pid in pids} - {GROUP, BEHIND, SEARCH}
        found = {path.name for path in self.folder.iterdir() if path.is_dir()}
        self._set = {name: limit for name, limit in self._set.items() if name in found}
        capped = COOLING if self._heat.hot() else CAPPED
        for name in found:
            limit = SEARCHES if name == SEARCH else FREE if name in free else capped
            if self._set.get(name) == limit:
                continue
            try:
                (self.folder / name / "io.max").write_text(f"{self.disk} {limit}\n", encoding="utf-8")
                if name == SEARCH:
                    (self.folder / name / "io.bfq.weight").write_text(WEIGHT, encoding="utf-8")
            except OSError:  # the group is gone
                continue
            self._set[name] = limit
        for name in found & {GROUP, SEARCH}:
            self._drop(self.folder / name, self._spare(self.folder / name))
        self._make_room(found - free - {GROUP, SEARCH})

    def _make_room(self, names: Iterable[str]) -> None:
        """Drop what the slice lacks of `ROOM` under its cap, from the groups that hold the most files first."""
        try:
            cap = (self.folder / "memory.max").read_text(encoding="utf-8").strip()
            now = int((self.folder / "memory.current").read_text(encoding="utf-8"))
        except OSError:
            return
        lacks = now + ROOM - int(cap) if cap.isdigit() else 0  # `max`: no cap
        if lacks <= 0:
            return
        spare = {name: self._spare(self.folder / name) for name in names}
        for name in sorted(spare, key=lambda name: (-spare[name], name)):
            drop = min(lacks, spare[name])
            self._drop(self.folder / name, drop)
            lacks -= drop

    @staticmethod
    def _spare(group: Path) -> int:
        """Return the bytes of files the group has in memory beyond `KEEP` and the mapped ones."""
        try:
            stat = dict(
                line.split() for line in (group / "memory.stat").read_text(encoding="utf-8").splitlines()
            )
        except OSError:  # the group is gone
            return 0
        # Not its `file`: that counts shared memory too, which cannot be dropped.
        held = int(stat.get("active_file", 0)) + int(stat.get("inactive_file", 0))
        return max(held - int(stat.get("file_mapped", 0)) - KEEP, 0)

    @staticmethod
    def _drop(group: Path, size: int) -> None:
        """Drop that many bytes of the group's files from memory; its data stays (`swappiness=0`)."""
        if size <= 0:
            return
        with contextlib.suppress(OSError):  # the group is gone, or the kernel found less to drop
            (group / "memory.reclaim").write_text(f"{size} swappiness=0", encoding="utf-8")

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
