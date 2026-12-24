"""The board closes the windows of sessions that handed off long ago, and no other (21b9c44a-0, 2026-12-24)."""

from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from typing import TYPE_CHECKING

import pytest
from todoimpl.sessions import live
from todoimpl.term import capped, host, leftovers, status

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

CARD = "c-0"
pytestmark = pytest.mark.skipif(shutil.which("tmux") is None, reason="no tmux")


class Card:
    """A card's real tmux session; each window runs a stand-in for `claude` under a shell, as a handoff's does."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.handoffs = root / "handoff"
        self.handoffs.mkdir()
        self.live: dict[str, tuple[int, str]] = {}

    def window(self, sid: str, *, state: str = "idle", age: float | None = capped.WAIT + 60,
               below: str = "", focus: bool = False) -> None:  # fmt: skip
        ran = self.root / f"{sid}.pid"
        claude = f"echo $$ > {ran}; {below} read -r x"
        new = ["new-window", *([] if focus else ["-d"]), "-t", host.pane(CARD)]
        if not host.exists(CARD):
            new = ["new-session", "-d", "-s", host.name(CARD)]
        done = host.run(*new, f"sh -c '{claude}'; :")
        assert done.returncode == 0, done.stderr
        deadline = time.monotonic() + 10
        while not (ran.exists() and ran.read_text().strip()) and time.monotonic() < deadline:
            time.sleep(0.02)
        self.live[sid] = (int(ran.read_text()), state)
        if age is not None:
            path = self.handoffs / f"auto-{sid}.md"
            path.write_text("x", encoding="utf-8")
            os.utime(path, (time.time() - age, time.time() - age))

    def close(self, current: str) -> list[str]:
        (self.root / status.FILE).write_text(json.dumps({"session_id": current}), encoding="utf-8")
        return sorted(leftovers.close(self.root, CARD, time.time()))

    def windows(self) -> int:
        return len(host.run("list-windows", "-t", host.pane(CARD)).stdout.splitlines())


@pytest.fixture
def card(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Card]:
    made = Card(tmp_path)
    monkeypatch.setattr(host, "SOCKET", f"ti-test-{uuid.uuid4().hex[:8]}")
    monkeypatch.setattr(capped, "HANDOFF_DIR", made.handoffs)
    monkeypatch.setattr(live, "processes", lambda: made.live)
    yield made
    host.run("kill-server")


def test_the_windows_of_handed_off_sessions_close_and_the_cards_own_stays(card: Card) -> None:
    card.window("one")
    card.window("two", below="sleep 600 &")  # an MCP server: it shares claude's process session
    card.window("now", age=None, focus=True)
    assert card.close("now") == ["one", "two"]
    assert card.windows() == 1
    assert host.alive(CARD)
    assert card.close("now") == []


def test_a_window_that_may_still_be_needed_stays(card: Card) -> None:
    card.window("builds", below="setsid sleep 600 &")  # a command leads a process session of its own
    card.window("busy", state="busy")
    card.window("fresh", age=60)  # its continuation may still be on the way
    card.window("mine", age=None)  # it never handed off
    card.window("current")  # capped, nothing took over: Send starts the next one from its handoff
    card.window("shown", focus=True)
    assert card.close("current") == []
    assert card.windows() == 6
    del card.live["busy"]  # no claude there: a shell of his
    assert card.close("current") == []
    assert card.close("") == []
