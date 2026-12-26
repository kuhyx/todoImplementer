"""Run one `flutter test --experimental-faster-testing`, and fail it when its code does not compile.

In that mode flutter prints the compiler's errors, runs the tests all the same and says they passed: 3.50.3's
`runner.dart` never reads the compiler's error count. A type error in tunedeck passed 247 tests that way (9174cc3b).

`flutter_checked.py FLUTTER ARGS...`, which flutter_parts.py turns into for a suite too small to cut. It has a name of
its own because buildlock_room.sh and buildroom.py take what runs below a flutter_parts.py for a run in parts, and keep
4.6 GB for it, not 3. A run in parts uses the names below too.

Standard library only, like flutter_parts.py.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import threading

# The compiler's own line, `lib/a.dart:41:22: Error: ...` (a terminal's colour code may come first).
UNCOMPILED = re.compile(r"^\S.*?\.dart:\d+:\d+: Error: ", re.MULTILINE)
SAYS = "The code does not compile (the error is above), so this run failed."


def pass_signals(runs: list[subprocess.Popen[bytes]]) -> None:
    """Hand a signal that ends this process on to `runs`."""

    def stop(number: int, _frame: object) -> None:
        for run in runs:
            run.send_signal(number)
        sys.exit(128 + number)

    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(number, stop)


def main(command: list[str]) -> int:
    """Run `command`; return its exit code, or 1 when flutter passed code that does not compile."""
    runs: list[subprocess.Popen[bytes]] = []
    pass_signals(runs)
    run = subprocess.Popen(command, stderr=subprocess.PIPE)  # (the compiler's errors go there, a test's prints do not)
    runs.append(run)
    seen: list[bytes] = []

    def pass_on() -> None:
        while run.stderr and (some := os.read(run.stderr.fileno(), 1 << 16)):
            seen.append(some)
            sys.stderr.buffer.write(some)
            sys.stderr.buffer.flush()

    reader = threading.Thread(target=pass_on, daemon=True)
    reader.start()
    code = run.wait()
    reader.join(2)  # a process that flutter left behind may keep the pipe open
    if UNCOMPILED.search(b"".join(seen).decode(errors="replace")):
        print(SAYS, flush=True)
        return code or 1
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
