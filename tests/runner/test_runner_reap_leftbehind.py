"""A finished card's cleanup stops the windowless helpers its ended sessions left running, and nothing else (d2c43923)."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from typing import TYPE_CHECKING

import pytest
from todoimpl.board import state as store
from todoimpl.runner import leftbehind, reap
from todoimpl.sessions import live

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

CARD = f"{os.getpid():08x}-0"  # no other test run's helpers may match


@pytest.fixture
def start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., subprocess.Popen[bytes]]]:
    monkeypatch.setattr(live, "processes", lambda: {"alive": (1, "idle")})
    running: list[subprocess.Popen[bytes]] = []

    def run(name: str, *args: str, card: str = CARD, session: str = "gone",
            script: str = "read -r x") -> subprocess.Popen[bytes]:  # fmt: skip
        tool = tmp_path / name
        if not tool.exists():
            shutil.copy("/bin/bash", tool)
        env = {**os.environ, "TODOIMPL_CARD": card, "CLAUDE_CODE_SESSION_ID": session}
        argv = [str(tool), "-c", script, name, *args]
        running.append(subprocess.Popen(argv, env=env, stdin=subprocess.PIPE, cwd=tmp_path))  # noqa: S603
        return running[-1]

    yield run
    for process in running:
        process.kill()
        process.wait()


def finished(root: Path, stage: str = "done_manually") -> Path:
    run = root / CARD
    run.mkdir(parents=True)
    store.save(run, store.RunState(task_id=CARD, stage=stage))
    return run


def test_the_cleanup_stops_what_ended_sessions_left(start: Callable[..., subprocess.Popen[bytes]], tmp_path: Path) -> None:
    left = [start("chromium", "--headless=new"), start("flutter_tester"), start("Xvfb", ":99")]
    rep = reap.clean(finished(tmp_path / "runs"), apply=True)
    assert rep.helpers == sorted(p.pid for p in left)
    assert [p.wait(timeout=5) for p in left] == [-15] * 3


def test_it_leaves_windows_shared_tools_live_sessions_and_other_cards(start: Callable[..., subprocess.Popen[bytes]], tmp_path: Path) -> None:
    kept = [
        start("chromium"),  # a window
        start("unionfs"),  # the Flutter SDK's mount, which all cards share
        start("adb", "--headless"),
        start("flutter_tester", session="alive"),
        start("flutter_tester", session=""),
        start("flutter_tester", card="ffffffff-9"),
    ]
    assert reap.clean(finished(tmp_path / "runs"), apply=True).helpers == []
    assert all(p.poll() is None for p in kept)


def test_a_card_that_works_and_a_dry_run_stop_nothing(start: Callable[..., subprocess.Popen[bytes]], tmp_path: Path) -> None:
    left = start("flutter_tester")
    assert reap.clean(finished(tmp_path / "a", stage="term"), apply=True).helpers == []
    assert reap.clean(finished(tmp_path / "b"), apply=False).helpers == [left.pid]
    assert left.poll() is None


def test_a_browser_that_cleared_its_environment_ends_with_its_script(
    start: Callable[..., subprocess.Popen[bytes]], tmp_path: Path
) -> None:
    script = f"env -i sleep 60 & echo $! > {tmp_path}/pid; wait"
    start("chromium", "--headless", script=script)
    pid = tmp_path / "pid"
    while not pid.is_file() or not pid.read_text():
        time.sleep(0.01)
    browser = int(pid.read_text())
    assert browser in reap.clean(finished(tmp_path / "runs"), apply=True).helpers
    assert not leftbehind._runs(browser)  # noqa: SLF001


def test_a_browser_that_a_script_starts_counts(tmp_path: Path) -> None:
    assert leftbehind._windowless(["/bin/bash", "/usr/local/bin/chromium", "--headless"])  # noqa: SLF001
    assert not leftbehind._windowless(["/bin/bash", "/usr/local/bin/chromium"])  # noqa: SLF001
    assert leftbehind.of(CARD, tmp_path) == []


def test_the_browser_of_a_flutter_test_ends_only_once_its_flutter_is_gone(tmp_path: Path) -> None:
    """One ran for 80 minutes on 1.9 CPUs; it names no card, as a browser clears its environment (2026-12-28)."""
    argv = ("--headless", f"--user-data-dir={tmp_path}/flutter_tools.X/flutter_tools_chrome_device.Y")
    for pid, parent, name, words in (
        (7, 1, "systemd", ["/usr/lib/systemd/systemd", "--user"]),
        (8, 7, "dart", ["dart", "flutter_tools.snapshot", "test"]),
        (20, 7, "chromium", ["/usr/lib/chromium/chromium", *argv]),
        (21, 20, "chromium", ["/usr/lib/chromium/chromium", "--type=gpu-process"]),
        (30, 8, "chromium", ["/usr/lib/chromium/chromium", *argv]),  # its test still runs
        (40, 7, "chromium", ["/usr/lib/chromium/chromium", argv[1]]),  # a window
        (50, 7, "chromium", ["/usr/lib/chromium/chromium", "--headless", "--user-data-dir=/x/mine"]),
    ):
        entry = tmp_path / str(pid)
        entry.mkdir()
        end = " " if name == "chromium" else "\0"  # it writes its command as one text
        (entry / "cmdline").write_bytes(f"{end.join(words)}\0".encode())
        (entry / "stat").write_text(f"{pid} ({name}) S {parent} 0")
        (entry / "comm").write_text(f"{name}\n")
    assert leftbehind.browsers(tmp_path) == [20, 21]
