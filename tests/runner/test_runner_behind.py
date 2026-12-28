"""What a session from a terminal computes runs behind the held builds (d2c43923)."""

from __future__ import annotations

from pathlib import Path

import pytest
from todoimpl.runner import behind, holdceiling

SCOPE = "run-p1-i1.scope"
CLAUDE, SHELL, SCAN = 5, 6, 7
ENOUGH = int(behind.FULL * behind.WINDOW * behind.TICK)


class Pc:
    """A terminal (4) with `claude` (5), which runs a shell (6), and that a scan of all files (7)."""

    def __init__(self, tmp_path: Path) -> None:
        self.manager, self.proc, self.now = tmp_path / "user@1.service", tmp_path / "proc", 100.0
        self.scope = self.manager / behind.TERMINALS / SCOPE
        self.scope.mkdir(parents=True)
        for pid, parent, name in ((4, 1, "/usr/bin/zsh"), (CLAUDE, 4, "claude"), (SHELL, CLAUDE, "/usr/bin/zsh")):
            self.add(pid, parent, name)
        self.add(SCAN, SHELL, "gitleaks")
        self.behind = behind.Behind(self.manager, lambda: self.now)

    def add(self, pid: int, parent: int, name: str, group: str = f"{behind.TERMINALS}/{SCOPE}") -> None:
        folder = self.proc / str(pid)
        folder.mkdir(parents=True)
        self.uses(pid, 0, parent)
        (folder / "cmdline").write_text(f"{name}\0/\0")
        (folder / "cgroup").write_text(f"0::/user.slice/{self.manager.name}/{group}\n")
        with (self.manager / group / behind.PROCS).open("a") as fh:
            fh.write(f"{pid}\n")

    def uses(self, pid: int, ticks: int, parent: int) -> None:
        (self.proc / str(pid) / "stat").write_text(f"{pid} (a) b) S {parent} {'0 ' * 9}{ticks} 0 0 0 20 0\n")

    def look(self, *builds: int, after: float = behind.WINDOW) -> list[int]:
        """Look again `after` s later; return the processes written to the group behind the builds."""
        self.now += after
        group, written = self.manager / behind.GROUP, []
        self.behind.write = lambda to, pid: written.append(pid) if to == group else self.home.append((to, pid))
        self.home: list[tuple[Path, int]] = []
        self.behind.look(builds)
        return sorted(written)


@pytest.fixture
def pc(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Pc:
    monkeypatch.setattr(behind, "PROC", tmp_path / "proc")
    return Pc(tmp_path)


BUILD = 99  # of another session


def test_a_command_goes_behind_once_it_was_busy_in_two_windows_beside_a_build(pc: Pc) -> None:
    assert pc.look(BUILD) == []  # its first look: nobody knows how much it uses
    pc.uses(SCAN, ENOUGH, SHELL)
    assert pc.look(BUILD) == []
    pc.uses(SCAN, 2 * ENOUGH, SHELL)
    assert pc.look(BUILD, after=1) == []
    assert pc.look(BUILD, after=behind.WINDOW - 1) == [SHELL, SCAN]  # with all it starts later
    assert (pc.manager / behind.GROUP / "cpu.idle").read_text() == "1"


def test_many_short_processes_count_together(pc: Pc) -> None:
    pc.look(BUILD)
    pc.uses(SHELL, ENOUGH, CLAUDE)  # the kernel adds what an ended child used to its parent
    pc.look(BUILD)
    pc.uses(SHELL, 2 * ENOUGH, CLAUDE)
    assert pc.look(BUILD) == [SHELL, SCAN]


@pytest.mark.parametrize("why", ["little", "no build", "one window", "the terminal"])
def test_everything_else_stays(pc: Pc, why: str) -> None:
    pid, parent = (4, 1) if why == "the terminal" else (SCAN, SHELL)
    builds = [] if why == "no build" else [BUILD]
    pc.look(*builds)
    pc.uses(pid, ENOUGH - (why == "little"), parent)
    pc.look(*builds)
    pc.uses(pid, ENOUGH if why == "one window" else 2 * ENOUGH - 2 * (why == "little"), parent)
    assert pc.look(*builds) == []


def test_a_build_and_a_session_inside_stay(pc: Pc) -> None:
    pc.add(8, SHELL, "claude")
    pc.add(9, SHELL, "go")
    pc.look(9)
    for step in (1, 2):
        pc.uses(SCAN, step * ENOUGH, SHELL)
        moved = pc.look(9)
    assert moved == [SHELL, SCAN]


def test_a_program_of_his_own_stays(pc: Pc) -> None:
    (pc.manager / behind.TERMINALS / "game.scope").mkdir()
    pc.add(20, 1, "game", f"{behind.TERMINALS}/game.scope")
    pc.look(BUILD)
    for step in (1, 2):
        pc.uses(20, step * 9 * ENOUGH, 1)
        assert pc.look(BUILD) == []


def test_a_build_that_starts_below_a_moved_command_goes_home(pc: Pc) -> None:
    (pc.manager / behind.GROUP).mkdir()
    for pid, parent in ((30, CLAUDE), (31, 30)):
        pc.add(pid, parent, "sh", behind.GROUP)
    pc.look(31)
    assert pc.home == [(pc.scope, 31)]


def test_the_hold_ceiling_looks_with_the_builds_it_holds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[set[int]] = []

    class Spy:
        def look(self, builds: set[int]) -> None:
            seen.append(set(builds))

    monkeypatch.setattr(holdceiling.buildlock, "root", lambda: tmp_path)
    holdceiling.Ceiling(None, behind=Spy()).measure()
    assert seen == [set()]
