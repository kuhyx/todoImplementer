"""A walk over many files leaves its card's group, so it is limited also while the card builds (d2c43923)."""

from __future__ import annotations

from pathlib import Path

import pytest
from todoimpl.runner import deadwait, search, walks

CARD, WALK = "a.scope", 7
ENOUGH = int(walks.FAST * walks.WINDOW)


class Slice:
    """The board's slice with one card: `claude` (5) runs a shell (6), and that a walk (7)."""

    def __init__(self, tmp_path: Path) -> None:
        self.folder, self.proc, self.now = tmp_path / walks.SLICE, tmp_path / "proc", 100.0
        (self.folder / CARD).mkdir(parents=True)
        for pid, parent, name in ((5, 1, "claude"), (6, 5, "/usr/bin/zsh"), (WALK, 6, "du")):
            self.add(pid, parent, name)
        self.walks = walks.Walks(self.folder, lambda: self.now)

    def add(self, pid: int, parent: int, name: str, group: str = CARD) -> None:
        (self.proc / str(pid)).mkdir(parents=True)
        (self.proc / str(pid) / "stat").write_text(f"{pid} (a) b) S {parent} 0 0\n")
        (self.proc / str(pid) / "cmdline").write_text(f"{name}\0/\0")
        (self.proc / str(pid) / "cgroup").write_text(f"0::/user.slice/{walks.SLICE}/{group}\n")
        self.reads(pid, 0)
        with (self.folder / group / walks.PROCS).open("a") as fh:
            fh.write(f"{pid}\n")

    def reads(self, pid: int, total: int) -> None:
        (self.proc / str(pid) / "io").write_text(f"rchar: 1\nread_bytes: {total}\nwrite_bytes: 0\n")

    def look(self, *builds: int, after: float = walks.WINDOW, group: str = walks.GROUP) -> str:
        """Look again `after` s later; return what was written to the group of the walks (or to `group`)."""
        self.now += after
        self.walks.look(builds)
        path = self.folder / group / walks.PROCS
        return path.read_text() if path.exists() else ""


@pytest.fixture
def pc(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Slice:
    monkeypatch.setattr(walks, "PROC", tmp_path / "proc")
    return Slice(tmp_path)


def test_a_walk_moves_once_it_read_fast_in_two_windows_in_a_row(pc: Slice) -> None:
    assert pc.look() == ""  # its first look: nobody knows how fast it reads
    pc.reads(WALK, ENOUGH)
    assert pc.look() == ""
    pc.reads(WALK, 2 * ENOUGH)
    assert pc.look(after=1) == ""
    assert pc.look(after=walks.WINDOW - 1) == f"{WALK}\n"


def test_a_shell_whose_build_ended_stays(pc: Slice) -> None:
    pc.look()
    for _ in range(3):  # the kernel adds all that the build read to its parent at once
        pc.reads(6, 100 * ENOUGH)
        assert pc.look() == ""


@pytest.mark.parametrize("why", ["slow", "a build", "the session itself", "gone"])
def test_everything_else_stays_with_its_card(pc: Slice, why: str) -> None:
    pid = 5 if why == "the session itself" else WALK
    pc.look()
    pc.reads(pid, ENOUGH)
    pc.look()
    pc.reads(pid, 2 * ENOUGH - (why == "slow"))
    if why == "gone":
        (pc.proc / str(WALK) / "io").unlink()
    assert pc.look(*([WALK] if why == "a build" else [])) == ""


def test_a_build_below_a_moved_process_goes_back_to_its_card(pc: Slice) -> None:
    (pc.folder / walks.GROUP).mkdir()
    pc.add(8, 6, "python3", walks.GROUP)
    pc.add(9, 8, "flutter", walks.GROUP)
    pc.add(10, 1, "flutter", walks.GROUP)  # its card is gone: it stays
    (pc.folder / CARD / walks.PROCS).write_text("")
    pc.look(9, 10)
    assert (pc.folder / CARD / walks.PROCS).read_text() == "9\n"


def test_a_search_stays_in_its_own_group_and_a_build_below_it_goes_home(pc: Slice) -> None:
    (pc.folder / search.GROUP).mkdir()
    pc.add(8, 6, "bfs", search.GROUP)
    pc.add(9, 8, "flutter", search.GROUP)
    for total in range(3):
        pc.reads(8, 2 * total * ENOUGH)
        assert pc.look(9) == ""
    assert (pc.folder / CARD / walks.PROCS).read_text().split()[-1] == "9"


@pytest.mark.parametrize("parent", [21, 1])
def test_a_search_of_his_own_session_goes_to_the_searches_and_his_own_find_stays(pc: Slice, parent: int) -> None:
    scope = pc.folder.parent / walks.TERMINALS / "run-1.scope"
    scope.mkdir(parents=True)
    pc.add(20, 1, "claude", f"../{walks.TERMINALS}/{scope.name}")
    pc.add(21, 20, "/usr/bin/zsh", f"../{walks.TERMINALS}/{scope.name}")
    pc.add(22, parent, "bfs", f"../{walks.TERMINALS}/{scope.name}")
    pc.add(23, 21, "python3", f"../{walks.TERMINALS}/{scope.name}")
    for total in range(3):
        for pid in (20, 21, 22, 23):
            pc.reads(pid, total * ENOUGH)
        assert pc.look() == ""
    moved = pc.folder / search.GROUP / walks.PROCS
    assert (moved.read_text() if moved.exists() else "") == ("22\n" if parent == 21 else "")


def test_a_group_that_went_away_meanwhile_is_no_error(pc: Slice) -> None:
    pc.look()
    pc.reads(WALK, ENOUGH)
    pc.look()
    pc.reads(WALK, 2 * ENOUGH)
    (pc.folder / walks.GROUP).write_text("")  # no folder can be made
    pc.now += walks.WINDOW
    pc.walks.look([])
    assert walks.group_of(WALK) == CARD


def test_the_group_is_no_unit_of_a_card() -> None:
    assert not Path(walks.GROUP).match("*.s*")  # `deadwait._units` takes those for a card's jobs
    assert deadwait.CGROUP
