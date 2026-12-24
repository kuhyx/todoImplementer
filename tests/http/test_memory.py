"""The server's malloc limits are set, and a big freed buffer leaves the process."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

SERVER = Path(__file__).resolve().parents[2] / "server"
CHECK = """
from todoimpl import memory
from pathlib import Path
def rss(): return int(Path("/proc/self/statm").read_text().split()[1]) * 4096
assert memory.tune(every=0.05)
before = rss()
held = [b"x" * 1_000_000 for _ in range(100)]
assert rss() - before > 80e6
del held
assert rss() - before < 10e6
"""


def test_freed_buffers_go_back_to_the_system() -> None:
    env = {**os.environ, "PYTHONPATH": str(SERVER)}
    done = subprocess.run([sys.executable, "-c", CHECK], capture_output=True, text=True, check=False, env=env)
    assert done.returncode == 0, done.stderr
