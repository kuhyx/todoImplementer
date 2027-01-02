"""What a session computes besides its builds runs behind the held builds (d2c43923)."""

from __future__ import annotations

from pathlib import Path

import pytest
from todoimpl.runner import behind, diskshare, halves, holdceiling, walks

DEPLOY = Path(__file__).parents[2] / "deploy"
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
    assert (pc.manager / behind.GROUP / "io.weight").read_text() == "1"  # below the 20 of the builds' slice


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


@pytest.mark.parametrize("starter", ["claude", "he himself"])
def test_what_a_command_of_a_session_left_running_goes_behind(pc: Pc, starter: str) -> None:
    (pc.proc / "2").mkdir()
    (pc.proc / "2" / "comm").write_text("systemd\n")  # it takes over what has lost its shell
    pc.add(40, 2, "bash")
    pc.add(41, 40, "godot")
    (pc.proc / "40" / "environ").write_text(f"HOME=/h\0{behind.OF_CLAUDE if starter == 'claude' else 'A=1'}\0")
    for step in range(3):
        pc.uses(41, step * ENOUGH, 40)
        moved = pc.look(BUILD)
    assert moved == ([40, 41] if starter == "claude" else [])


def test_a_build_that_starts_below_a_moved_command_goes_home(pc: Pc) -> None:
    (pc.manager / behind.GROUP).mkdir()
    for pid, parent in ((30, CLAUDE), (31, 30)):
        pc.add(pid, parent, "sh", behind.GROUP)
    pc.look(31)
    assert pc.home == [(pc.scope, 31)]


def test_a_build_whose_home_a_restart_forgot_still_leaves_the_idle_class(card: Card) -> None:
    """A script behind the builds ran its test runs there after a deploy: 62 s for 43 s of work (2027-01-02)."""
    (card.manager / behind.CARDS).mkdir()
    for pid, parent in ((40, 2), (41, 40), (42, 41)):  # the script outlived its session; 41 is its build
        card.add(pid, parent, "sh", behind.CARDS)
    card.look(41, 42)
    builds = card.manager / behind.BUILDS
    assert sorted(card.home) == [(builds, 41), (builds, 42)]
    assert builds.is_dir()
    assert not (builds / "cpu.idle").exists()


BROWSER, PAGE = 50, 51


def browser(pc: Pc, parent: int, flag: str = behind.HEADLESS) -> None:
    """Start a browser below `parent`: it gets a scope of its own among kuhy's programs."""
    group = f"{behind.TERMINALS}/app-org.chromium.Chromium.slice/app-org.chromium.Chromium-{BROWSER}.scope"
    (pc.manager / group).mkdir(parents=True)
    pc.add(BROWSER, parent, f"chromium\0{flag}", group)
    pc.add(PAGE, BROWSER, "chromium\0--type=renderer", group)


@pytest.mark.parametrize("flag", [behind.HEADLESS, "--new-window"])
def test_a_browser_that_left_the_group_counts_for_its_command_unless_it_has_a_window(pc: Pc, flag: str) -> None:
    browser(pc, SCAN, flag)
    for step in range(3):
        pc.uses(PAGE, step * ENOUGH, BROWSER)
        moved = pc.look(BUILD)
    assert moved == ([SHELL, SCAN, BROWSER, PAGE] if flag == behind.HEADLESS else [])


@pytest.mark.parametrize("why", ["it follows", "a window", "a build", "another program"])
def test_a_browser_that_a_moved_command_starts_later_follows_at_once(pc: Pc, why: str) -> None:
    (pc.manager / behind.GROUP).mkdir()
    pc.add(30, CLAUDE, "node", behind.GROUP)
    browser(pc, 1 if why == "another program" else 30, "--new-window" if why == "a window" else behind.HEADLESS)
    moved = pc.look(BROWSER if why == "a build" else BUILD, after=1)
    assert moved == ([BROWSER, PAGE] if why == "it follows" else [])


class Card(Pc):
    """The same session in the terminal of a card, whose group is `HOME`; the user's systemd is process 2."""

    HOME = f"{walks.SLICE}/tmux-spawn-1.scope"

    def __init__(self, tmp_path: Path) -> None:
        (tmp_path / "user@1.service" / self.HOME).mkdir(parents=True)
        super().__init__(tmp_path)
        self.names(2, "systemd")

    def add(self, pid: int, parent: int, name: str, group: str = HOME) -> None:
        super().add(pid, parent, name, group)

    def names(self, pid: int, comm: str) -> None:
        (self.proc / str(pid)).mkdir(exist_ok=True)
        (self.proc / str(pid) / "comm").write_text(f"{comm}\n")

    def cards(self, *builds: int) -> list[int]:
        """Look again; return the processes written to the cards' group behind the builds."""
        self.look(*builds)
        return sorted(pid for to, pid in self.home if to == self.manager / behind.CARDS)

    def busy(self, pid: int, parent: int, *builds: int) -> list[int]:
        """Let a process compute for three looks; return what the last one moved."""
        for step in range(3):
            self.uses(pid, step * ENOUGH, parent)
            moved = self.cards(*builds or (BUILD,))
        return moved


@pytest.fixture
def card(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Card:
    for module in (behind, walks):
        monkeypatch.setattr(module, "PROC", tmp_path / "proc")
    return Card(tmp_path)


def test_a_command_of_a_card_goes_behind_with_the_limit_of_the_side_jobs(card: Card) -> None:
    assert card.busy(SCAN, SHELL) == [SHELL, SCAN]
    group = card.manager / behind.CARDS
    assert (group / "cpu.idle").read_text() == "1"
    percent = int((group / "cpu.max").read_text().split()[0]) // 1000
    assert f"CPUQuota={percent}%" in (DEPLOY / "todoimpl-side.slice").read_text()


def test_loops_that_a_command_left_running_count_together_and_an_idle_server_stays(card: Card) -> None:
    loops = range(40, 76)  # 36 with half a CPU each; what started them has ended, and systemd took them over
    for pid in (*loops, 80):
        card.add(pid, 2, "sh")
    for step in range(3):
        for pid in loops:
            card.uses(pid, step * ENOUGH // 4, 2)
        moved = card.cards(BUILD)
    assert moved == [*loops]


def test_what_two_cards_left_running_does_not_count_together(card: Card) -> None:
    (card.manager / walks.SLICE / "tmux-spawn-2.scope").mkdir()
    card.add(40, 2, "sh")
    card.add(41, 2, "sh", f"{walks.SLICE}/tmux-spawn-2.scope")
    for step in range(3):
        for pid in (40, 41):
            card.uses(pid, step * ENOUGH // 2, 2)
        assert card.cards(BUILD) == []


def test_a_loop_goes_behind_from_the_group_of_the_walks_also_without_a_session(card: Card) -> None:
    (card.manager / walks.SLICE / walks.GROUP).mkdir()
    card.add(40, 2, "sh", f"{walks.SLICE}/{walks.GROUP}")
    (card.manager / card.HOME / behind.PROCS).write_text("")
    assert card.busy(40, 2) == [40]


@pytest.mark.parametrize("why", ["the terminal", "a build", "an emulator", "another unit"])
def test_what_else_a_card_runs_stays(card: Card, why: str) -> None:
    pid, parent = (4, 3) if why == "the terminal" else (40, 2)
    card.names(3, "tmux: server")
    if pid != 4:
        service = f"{walks.SLICE}/todoimpl-1.slice/turn.service"
        (card.manager / service).mkdir(parents=True)
        card.add(pid, parent, "x", service if why == "another unit" else card.HOME)
    if why == "an emulator":
        card.names(pid, "qemu-system-x86")
    assert card.busy(pid, parent, *([pid] if why == "a build" else [])) == []


def test_a_build_or_an_emulator_below_a_moved_loop_goes_back_to_its_card(card: Card) -> None:
    home, group = card.manager / card.HOME, card.manager / behind.CARDS
    card.add(40, 2, "sh")
    card.busy(40, 2)
    for pid, parent in ((40, 2), (42, 40), (43, 40)):
        (card.proc / str(pid)).exists() or card.add(pid, parent, "sh", behind.CARDS)
    (group / behind.PROCS).write_text("40\n42\n43\n")
    card.names(43, "qemu-system-x86")
    card.look(42)
    assert sorted(card.home) == [(home, 42), (home, 43)]


def test_the_group_is_known_to_the_halves_the_walks_and_the_disk_share(
    card: Card, monkeypatch: pytest.MonkeyPatch
) -> None:
    slice_, group = card.manager / walks.SLICE, card.manager / behind.CARDS
    group.mkdir()
    card.add(40, 2, "sh", behind.CARDS)
    (group / "cpu.idle").write_text("1")
    monkeypatch.setattr(halves, "MANAGER", card.manager)
    assert halves.background() == {40}  # off the cores of the builds
    assert 40 not in walks.Walks(slice_)._pids()  # it would leave the idle class
    (slice_ / diskshare.CONTROL).write_text("io\n")
    monkeypatch.setattr(diskshare, "disk_of", lambda _path: "259:0")
    diskshare.DiskShare(card.proc, slice_).look([40])
    assert (group / "io.max").read_text() == f"259:0 {diskshare.CAPPED}\n"


def test_the_hold_ceiling_looks_with_the_builds_it_holds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[set[int]] = []

    class Spy:
        def look(self, builds: set[int]) -> None:
            seen.append(set(builds))

    monkeypatch.setattr(holdceiling.buildlock, "root", lambda: tmp_path)
    holdceiling.Ceiling(None, behind=Spy()).measure()
    assert seen == [set()]


def test_a_browser_of_a_card_goes_to_the_group_of_the_cards(card: Card) -> None:
    browser(card, SCAN)
    assert card.busy(PAGE, BROWSER) == [SHELL, SCAN, BROWSER, PAGE]
    (card.manager / card.HOME / behind.PROCS).write_text(f"4\n{CLAUDE}\n")
    (card.manager / behind.CARDS / behind.PROCS).write_text(f"{SHELL}\n{SCAN}\n")
    assert card.cards(BUILD) == [BROWSER, PAGE]


def test_a_browser_whose_command_has_ended_stays(card: Card) -> None:
    browser(card, 2)
    assert card.busy(PAGE, BROWSER) == []
