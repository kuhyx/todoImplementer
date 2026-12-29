"""A PC whose build slot, load and waits the tests of a held build decide (`runner/contention.py`)."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from contract_lib import validate
from todoimpl.errors.sources import state_base
from todoimpl.runner import buildlock, buildqueue, contention, heavybuild, holdceiling

START = 1_800_000_000.0
PID = 4_000_001  # no such process: what the tests do not fake reads nothing


class Pc:
    """A build slot whose holder gets `share` of the CPU its `threads` threads ask for."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
        self.now, self.cpu, self.waited, self.blind = START, 0.0, 0.0, False
        self.waits: contention.Waits | None = None
        self.held: list[buildqueue.Ticket] = []
        monkeypatch.setenv("TODOIMPL_HOME", str(home))
        monkeypatch.setattr(holdceiling, "time", SimpleNamespace(time=lambda: self.now, monotonic=time.monotonic))
        monkeypatch.setattr(holdceiling, "_read", lambda _path: buildlock.WRAPPER)
        monkeypatch.setattr(holdceiling, "_sample", lambda pid: (self.cpu, 0, frozenset({pid, pid + 1}), False))
        monkeypatch.setattr(buildqueue, "listing", lambda _base: self.held)
        monkeypatch.setattr(contention, "threads", self.threads)
        monkeypatch.setattr(contention, "width", lambda _pids: 16.0)
        monkeypatch.setattr(contention, "waits", lambda _pids: self.waits)
        monkeypatch.setattr(contention, "periods", lambda _pid: (int(self.now * 10), int(self.now * 8)))
        monkeypatch.setattr(os, "getloadavg", lambda: (45.0, 40.0, 40.0))
        self.ceiling = holdceiling.Ceiling(object())

    def threads(self, pids: list[int]) -> contention.Threads:
        return {} if self.blind else {pids[0]: (self.cpu, self.waited)}

    def build(self, seq: int, command: str, wall: float, share: float, **each: float) -> None:
        """Run a build of one thread that gets `share` of a CPU for `wall` s.

        `each`: the share of the time it stood still for a disk (`disk`), what other work moved on the disk in a
        second (`others`), and what every second adds to the other fields of `contention.Waits`. `restart`: the board
        restarts after that many s, and looks again 10 s later.
        """
        disk, others = each.pop("disk", 0.0), each.pop("others", 0.0)
        restart = self.now + each.pop("restart", wall + 1)
        self.cpu = self.waited = 0.0
        since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.now))
        self.held = [buildqueue.Ticket(seq, PID + seq, "held", "c1-0", command, since)]
        end = self.now + wall
        while self.now < end:
            self.now += contention.STEP
            self.cpu += contention.STEP * share
            self.waited += contention.STEP * (1 - share - max(each.get("memory", 0.0), disk))
            if self.waits is not None:
                now = {name: getattr(self.waits, name) + contention.STEP * more for name, more in each.items()}
                disks = self.waits.disks + contention.STEP * (others + each.get("moved", 0.0))
                self.waits = self.waits._replace(**now, still=disk, disks=disks)
            if restart < self.now < restart + 10:
                self.ceiling = holdceiling.Ceiling(object())
                continue
            self.ceiling.measure()
        self.held = []
        self.ceiling.measure()


@pytest.fixture
def pc(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Pc:
    """Return a PC whose every build ran in kuhyx/demo."""
    monkeypatch.setattr(heavybuild, "repo_in", lambda _cwd: "kuhyx/demo")
    return Pc(monkeypatch, tmp_path)


def errors() -> list[dict[str, object]]:
    path = state_base() / "app-errors" / heavybuild.FILE
    if not path.exists():
        return []
    data = json.loads(path.read_text())
    validate("app-error", data, "report")
    return list(data["errors"])


def lines(tmp_path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in (tmp_path / heavybuild.LOG).read_text().splitlines()]
