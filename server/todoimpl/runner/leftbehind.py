"""Windowless helpers a finished card's sessions left running (d2c43923).

A session starts a headless browser, an `Xvfb` or a `flutter test` and ends before it: the helper goes on for days.
2026-12-27: two such browsers held 1.9 GB of RAM, and one had used 2.6 h of CPU. Their cwd also kept the
card's worktrees on the disk (`reap.refusal`: "a live process works in it").

`of` names a process only when all of this holds: it carries the card's id, the claude session that started it is
gone, it is no user service (`units.py` has those), and it is of a kind that nobody can see or share. All others stay:
the Flutter SDK's `unionfs` mount, an `adb` server or a browser window may serve other cards or kuhy.

`browsers` finds what no card's id leads to, at any time: the headless Chromium of a `flutter test --platform chrome`
whose `flutter` died. It has a profile of that one run, so nobody can use it again. On 2026-12-28 one used 1.9 CPUs
for 80 minutes, more than any other program, in a group of its own that no limit of the board reaches.
"""

from __future__ import annotations

import os
import signal
import time
from pathlib import Path

from todoimpl.sessions import live

CARD_VAR = "TODOIMPL_CARD"  # both are set in the card's terminal (`term/host.py`, Claude Code)
SESSION_VAR = "CLAUDE_CODE_SESSION_ID"
ALWAYS = frozenset({"Xvfb", "flutter_tester"})  # these have no window at all
HEADLESS = frozenset({"chrome", "chrome-headless-shell", "chromium", "godot", "google-chrome", "headless_shell"})
FLUTTER = "/flutter_tools_chrome_device."  # in the profile's path of a browser that `flutter` starts
SHELLS = frozenset({"bash", "sh"})  # /usr/local/bin/chromium is a script
GRACE = 5.0  # seconds a stopped process gets to end, before the cleanup looks at the cwds
PROC = Path("/proc")


def _words(path: Path) -> list[str]:
    return path.read_bytes().decode(errors="replace").rstrip("\0").split("\0")


def _argv(entry: Path) -> list[str]:
    """Return a process's command; Chromium writes its own as one text, with spaces in place of the ends."""
    words = _words(entry / "cmdline")
    return words[0].split(" ") if len(words) == 1 else words


def _windowless(argv: list[str]) -> bool:
    names = [Path(word).name for word in argv[:2]]
    name = names[1] if names[0] in SHELLS and len(names) > 1 else names[0]
    return name in ALWAYS or (name in HEADLESS and any(word.startswith("--headless") for word in argv))


def of(card: str, proc: Path = PROC) -> list[int]:
    """Return the pids of the windowless helpers that ended sessions of `card` left running, and all under them.

    A browser clears its own environment: only the script that started it still names the card.
    """
    running, found = live.processes(), []
    for entry in proc.glob("[0-9]*"):
        try:
            env = dict(word.partition("=")[::2] for word in _words(entry / "environ"))
            if env.get(CARD_VAR) != card or env.get(SESSION_VAR, "") in {"", *running}:
                continue
            service = (entry / "cgroup").read_text(encoding="utf-8").strip().endswith(".service")
            if not service and _windowless(_argv(entry)):
                found.append(int(entry.name))
        except OSError:  # it ended meanwhile, or is another user's
            continue
    return sorted(_below(found, proc)) if found else []


def browsers(proc: Path = PROC) -> list[int]:
    """Return the pids of the headless browsers whose `flutter` is gone, and all under them."""
    found = []
    for entry in proc.glob("[0-9]*"):
        try:
            argv = _argv(entry)
            if not any(word.startswith("--user-data-dir=") and FLUTTER in word for word in argv) or not _windowless(argv):
                continue
            parent = (entry / "stat").read_text(encoding="utf-8", errors="replace").rpartition(")")[2].split()[1]
            if (proc / parent / "comm").read_text(encoding="utf-8").strip() == "systemd":  # it takes over orphans
                found.append(int(entry.name))
        except OSError, IndexError:  # it ended meanwhile, or is another user's
            continue
    return sorted(_below(found, proc)) if found else []


def _below(pids: list[int], proc: Path) -> set[int]:
    """Return `pids` and every process under them."""
    children: dict[int, list[int]] = {}
    for entry in proc.glob("[0-9]*/stat"):
        try:
            parent = entry.read_text(encoding="utf-8", errors="replace").rpartition(")")[2].split()[1]
        except OSError, IndexError:
            continue  # it ended meanwhile
        children.setdefault(int(parent), []).append(int(entry.parent.name))
    found, left = set(), list(pids)
    while left:
        if (at := left.pop()) not in found:
            found.add(at)
            left += children.get(at, [])
    return found


def stop(pids: list[int], grace: float = GRACE, how: signal.Signals = signal.SIGTERM) -> None:
    """Send `pids` the signal `how` and wait up to `grace` seconds for them; one that stays is left for the next sweep."""
    left = set()
    for pid in pids:
        try:
            os.kill(pid, how)
            left.add(pid)
        except OSError:
            continue
    end = time.monotonic() + grace
    while left and time.monotonic() < end:
        time.sleep(0.05)
        left = {pid for pid in left if (PROC / str(pid) / "cwd").is_symlink() and _runs(pid)}


def _runs(pid: int) -> bool:
    try:
        return (PROC / str(pid) / "stat").read_text(encoding="utf-8").rpartition(")")[2].split()[0] != "Z"
    except OSError:
        return False
