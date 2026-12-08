"""Run one babysitter session detached from the server: `python -m todoimpl.babysit.host <dir>` (T2687).

The session deploys the board, and a deploy restarts the server, so it runs as its own transient unit
(`launch.start_unit`), like a turn. `<dir>/invoke.json` holds argv, cwd, env and the time limit (mode 0600,
deleted once read); the output goes to `<dir>/stream.jsonl`, and `<dir>/exit.json` says how it ended.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

INVOKE = "invoke.json"
STREAM = "stream.jsonl"
EXIT = "exit.json"


def main(folder: Path) -> int:
    """Run the session; always write `exit.json`."""
    started = time.time()
    try:
        spec = json.loads((folder / INVOKE).read_text(encoding="utf-8"))
        (folder / INVOKE).unlink(missing_ok=True)
    except (OSError, ValueError) as exc:
        _exit(folder, started, None, f"no invocation: {exc}")
        return 2
    try:
        with (folder / STREAM).open("ab") as out:
            done = subprocess.run(  # noqa: S603 - argv from the server, no shell
                spec["argv"], cwd=spec["cwd"], env=spec["env"], stdin=subprocess.DEVNULL,
                stdout=out, stderr=subprocess.STDOUT, timeout=float(spec["timeout"]), check=False,
            )  # fmt: skip
    except subprocess.TimeoutExpired:
        _exit(folder, started, None, f"timed out after {spec['timeout']} s")
        return 3
    except OSError as exc:
        _exit(folder, started, None, f"could not run: {exc}")
        return 2
    _exit(folder, started, done.returncode, "")
    return 0


def _exit(folder: Path, started: float, code: int | None, error: str) -> None:
    data = {"code": code, "error": error, "started": started, "ended": time.time()}
    (folder / EXIT).write_text(json.dumps(data), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
