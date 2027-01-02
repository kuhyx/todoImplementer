"""One card's search through many files leaves the disk to the builds (d2c43923)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from heavybuild_pc import PID, Pc, pc
from todoimpl.runner import buildqueue, diskshare, holdceiling, search, walks

__all__ = ["pc"]  # the fixture

DROPIN = Path(__file__).parents[2] / "deploy" / "tmux-spawn-.scope.d" / "50-oom.conf"
CAP = f"259:0 rbps={diskshare.LIMIT} riops={diskshare.READS}\n"  # a walk over many files reads few bytes
FREE = "259:0 rbps=max riops=max\n"
SLICE_CAP = 18 << 30


@pytest.fixture
def share(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> diskshare.DiskShare:
    """Return the limits of a slice with two cards; process 7 runs in card `a`, 8 outside the board."""
    folder, proc = tmp_path / diskshare.SLICE, tmp_path / "proc"
    for name in ("a.scope", "b.scope"):
        (folder / name).mkdir(parents=True)
    (folder / diskshare.CONTROL).write_text("cpu memory pids\n")
    for pid, group in ((7, f"/user.slice/{diskshare.SLICE}/a.scope/deep"), (8, "/user.slice/app.slice/x")):
        (proc / str(pid)).mkdir(parents=True)
        (proc / str(pid) / "cgroup").write_text(f"0::{group}\n")
    monkeypatch.setattr(walks, "PROC", proc)
    monkeypatch.setattr(diskshare, "disk_of", lambda _path: "259:0")
    return diskshare.DiskShare(tmp_path, folder)


def _limit(share: diskshare.DiskShare, name: str) -> str:
    path = share.folder / name / "io.max"
    return path.read_text() if path.exists() else ""


def test_every_card_is_limited_but_the_one_that_builds(share: diskshare.DiskShare) -> None:
    share.look([7, 8, 9])  # 8 is no card's, 9 is gone
    assert (_limit(share, "a.scope"), _limit(share, "b.scope")) == (FREE, CAP)
    assert (share.folder / diskshare.CONTROL).read_text() == "+io"  # without it the kernel has no io.max
    share.look([])  # the build ended
    assert (_limit(share, "a.scope"), _limit(share, "b.scope")) == (CAP, CAP)


def test_the_group_of_the_walks_keeps_its_limit_whatever_runs_in_it(share: diskshare.DiskShare) -> None:
    (share.folder / walks.GROUP).mkdir()
    (walks.PROC / "7" / "cgroup").write_text(f"0::/user.slice/{diskshare.SLICE}/{walks.GROUP}\n")
    share.look([7])  # a build whose card is gone
    assert _limit(share, walks.GROUP) == CAP


def test_the_searches_share_a_lower_limit_and_the_lowest_weight(share: diskshare.DiskShare) -> None:
    (share.folder / search.GROUP).mkdir()
    (walks.PROC / "7" / "cgroup").write_text(f"0::/user.slice/{diskshare.SLICE}/{search.GROUP}\n")
    share.look([7])  # a build that a search started
    assert _limit(share, search.GROUP) == f"259:0 {diskshare.SEARCHES}\n"
    assert (share.folder / search.GROUP / "io.bfq.weight").read_text() == diskshare.WEIGHT


def test_a_limit_is_written_once_and_again_when_the_controller_was_off(share: diskshare.DiskShare) -> None:
    (share.folder / diskshare.CONTROL).write_text("cpu io memory\n")
    share.look([])
    (share.folder / "a.scope" / "io.max").unlink()
    share.look([])
    assert _limit(share, "a.scope") == ""
    (share.folder / diskshare.CONTROL).write_text("cpu memory\n")  # systemd took it away
    share.look([])
    assert _limit(share, "a.scope") == CAP


def _lacks(share: diskshare.DiskShare, missing: int) -> None:
    """Fill the slice until its room under the cap is `missing` bytes too small."""
    (share.folder / "memory.max").write_text(f"{SLICE_CAP}\n")
    (share.folder / "memory.current").write_text(f"{SLICE_CAP - diskshare.ROOM + missing}\n")


def _files(share: diskshare.DiskShare, name: str, spare: int) -> None:
    (share.folder / name).mkdir(exist_ok=True)
    (share.folder / name / "memory.stat").write_text(
        f"active_file 0\ninactive_file {diskshare.KEEP + spare}\n"
    )


def _dropped(share: diskshare.DiskShare, name: str) -> str:
    path = share.folder / name / "memory.reclaim"
    return path.read_text() if path.exists() else ""


def test_the_tools_files_stay_in_memory_while_the_slice_has_room(share: diskshare.DiskShare) -> None:
    """Each build read Gradle's and Flutter's own files from the disk again: 300 GB in 3 hours (0fad5588)."""
    _files(share, "b.scope", 5 << 30)
    _lacks(share, 0)
    share.look([])
    assert _dropped(share, "b.scope") == ""
    (share.folder / "memory.current").write_text(f"{SLICE_CAP}\n")
    (share.folder / "memory.max").write_text("max\n")  # a slice without a cap never fills
    share.look([])
    assert _dropped(share, "b.scope") == ""


def test_only_what_is_missing_goes_and_from_the_fullest_group_first(share: diskshare.DiskShare) -> None:
    for name, spare in (("a.scope", 1000), ("b.scope", 3000), ("c.scope", 2000)):
        _files(share, name, spare)
    _lacks(share, 4000)
    share.look([])
    assert _dropped(share, "b.scope") == "3000 swappiness=0"
    assert _dropped(share, "c.scope") == "1000 swappiness=0"
    assert _dropped(share, "a.scope") == ""


def test_a_search_and_a_walk_never_fill_the_memory(share: diskshare.DiskShare) -> None:
    for name in (search.GROUP, walks.GROUP):
        _files(share, name, 4096)
    share.look([])  # with room left
    assert _dropped(share, search.GROUP) == _dropped(share, walks.GROUP) == "4096 swappiness=0"


def test_only_a_card_without_a_build_gives_back_the_files_it_read(share: diskshare.DiskShare) -> None:
    _lacks(share, 1 << 30)
    for name in ("a.scope", "b.scope"):
        (share.folder / name / "memory.stat").write_text(
            f"file {1 << 40}\nactive_file 4096\ninactive_file {diskshare.KEEP}\n"
        )
    share.look([7])
    assert not (share.folder / "a.scope" / "memory.reclaim").exists()
    assert (share.folder / "b.scope" / "memory.reclaim").read_text() == "4096 swappiness=0"
    (share.folder / "b.scope" / "memory.reclaim").unlink()
    (share.folder / "b.scope" / "memory.stat").write_text(
        f"file {1 << 40}\nactive_file {diskshare.KEEP}\ninactive_file 0\n"
    )
    share.look([7])
    assert not (share.folder / "b.scope" / "memory.reclaim").exists()


def test_a_file_that_a_program_has_mapped_stays_in_memory(share: diskshare.DiskShare) -> None:
    _lacks(share, 1 << 30)
    model = 3 << 30  # a language model: dropped, its server reads it again at once, and so on without end
    stat = share.folder / "b.scope" / "memory.stat"
    stat.write_text(f"file_mapped {model}\nactive_file {model}\ninactive_file {diskshare.KEEP}\n")
    share.look([])
    assert not (share.folder / "b.scope" / "memory.reclaim").exists()
    stat.write_text(f"file_mapped {model}\nactive_file {model}\ninactive_file {diskshare.KEEP + 4096}\n")
    share.look([])
    assert (share.folder / "b.scope" / "memory.reclaim").read_text() == "4096 swappiness=0"


def test_a_new_card_is_limited_and_one_that_ended_is_forgotten(share: diskshare.DiskShare) -> None:
    share.look([])
    (share.folder / "a.scope" / "io.max").unlink()
    (share.folder / "a.scope").rmdir()
    (share.folder / "c.scope").mkdir()
    share.look([])
    assert _limit(share, "c.scope") == CAP
    (share.folder / "a.scope").mkdir()
    share.look([])
    assert _limit(share, "a.scope") == CAP


def test_a_pc_without_the_slice_or_a_single_disk_is_left_alone(
    share: diskshare.DiskShare, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    diskshare.DiskShare(tmp_path, tmp_path / "none").look([7])
    monkeypatch.setattr(diskshare, "disk_of", lambda _path: None)
    diskshare.DiskShare(tmp_path, share.folder).look([7])
    assert _limit(share, "a.scope") == ""


@pytest.mark.parametrize("partition", [True, False])
def test_the_limit_is_for_the_whole_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, partition: bool
) -> None:
    monkeypatch.setattr(diskshare, "BLOCK", tmp_path / "block")
    (tmp_path / "block").mkdir()
    assert diskshare.disk_of(tmp_path) is None  # tmpfs, btrfs: no block device of its own
    disk = tmp_path / "devices" / "nvme0n1"
    folder = disk / "nvme0n1p2" if partition else disk
    folder.mkdir(parents=True)
    (disk / "dev").write_text("259:0\n")
    if partition:
        (folder / "dev").write_text("259:2\n")
        (folder / "partition").write_text("2\n")
    device = tmp_path.stat().st_dev
    (tmp_path / "block" / f"{os.major(device)}:{os.minor(device)}").symlink_to(folder)
    assert diskshare.disk_of(tmp_path) == "259:0"


def test_the_hold_ceiling_names_every_process_of_the_held_builds(pc: Pc) -> None:
    seen: list[set[int]] = []

    class Record:
        def look(self, builds: set[int]) -> None:
            seen.append(builds)

    pc.held = [buildqueue.Ticket(1, PID, "held", "c1-0", "flutter build apk", "")]
    holdceiling.Ceiling(object(), disk=Record()).measure()  # type: ignore[arg-type]
    assert seen == [{PID, PID + 1}]


def test_systemd_sets_the_same_limit_after_its_next_start() -> None:
    lines = DROPIN.read_text().splitlines()
    assert f"IOReadBandwidthMax=/ {diskshare.LIMIT // 1_000_000}M" in lines
    assert f"IOReadIOPSMax=/ {diskshare.READS}" in lines


def _drive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return the temperature file of an NVMe drive; the disk's entry is a link to the disk below the drive."""
    drive, block = tmp_path / "nvme0", tmp_path / "block"
    (drive / "nvme0n1").mkdir(parents=True)
    (drive / "hwmon0").mkdir()
    block.mkdir()
    (block / "259:0").symlink_to(drive / "nvme0n1")
    monkeypatch.setattr(diskshare, "BLOCK", block)
    return drive / "hwmon0" / "temp1_input"


def test_a_disk_is_hot_until_it_has_cooled_down(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sensor = _drive(tmp_path, monkeypatch)
    sensor.write_text("69850\n")
    heat = diskshare.Heat("259:0")
    said = [heat.hot()]
    for degrees in (70, 69, 68, 69):
        sensor.write_text(f"{degrees * 1000}\n")
        said.append(heat.hot())
    assert said == [False, True, True, False, False]
    sensor.write_text("90000\n")
    assert heat.hot()
    sensor.unlink()
    assert not heat.hot()


def test_a_disk_without_a_sensor_is_never_hot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _drive(tmp_path, monkeypatch)
    assert not diskshare.Heat("259:0").hot()
    assert not diskshare.Heat(None).hot()


def test_while_the_disk_is_hot_a_card_without_a_build_reads_less(
    share: diskshare.DiskShare, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sensor = _drive(tmp_path, monkeypatch)
    sensor.write_text("72000\n")
    hot = diskshare.DiskShare(tmp_path, share.folder)
    hot.look([7])
    assert (_limit(hot, "a.scope"), _limit(hot, "b.scope")) == (FREE, f"259:0 {diskshare.COOLING}\n")
    sensor.write_text("60000\n")
    hot.look([7])
    assert (_limit(hot, "a.scope"), _limit(hot, "b.scope")) == (FREE, CAP)
