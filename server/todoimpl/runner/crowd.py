"""How much of the CPU time that a build left over other work used (d2c43923); `contention.Meter` asks."""

from __future__ import annotations

import os
from pathlib import Path

PROC = Path("/proc")


def cores(pids: list[int]) -> dict[int, float]:
    """Return the s that each CPU the processes may use was busy since the PC started, with whatever work."""
    may: set[int] = set()
    for pid in pids:
        try:
            may |= os.sched_getaffinity(pid)
        except OSError:  # it ended meanwhile
            continue
    lines = (line.split() for line in (PROC / "stat").read_text(encoding="utf-8").splitlines() if line.startswith("cpu"))
    ticks = {words[0][3:]: [int(w) for w in words[1:9]] for words in lines}  # user nice system idle iowait irq ...
    tick = os.sysconf("SC_CLK_TCK")
    return {int(n): (sum(t) - sum(t[3:5])) / tick for n, t in ticks.items() if n and int(n) in may}


def crowd(last: dict[int, float], now: dict[int, float], span: float, used: float) -> float:
    """Return the share of the CPU time a build left over in `span` s that other work used; 1 when nobody counted."""
    both = now.keys() & last.keys()
    if not both:
        return 1.0
    others = sum(now[n] - last[n] for n in both) - used
    return min(1.0, max(0.0, others) / max(len(both) * span - used, 0.01))
