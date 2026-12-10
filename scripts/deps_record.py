"""Record which functions each test file runs, so `make fast` reruns only the tests a change reaches (2026-11-28).

One `sys.monitoring` PY_START callback per code object (it disables itself after the first call, and is re-armed
whenever the running test file changes), so a recorded run costs little more than a plain one. A unit is a
repo file plus the outermost function or method a code object belongs to (`C.m`, `f` for `f.<locals>.g`), or
`<module>` for module and class bodies.

In-process (`pytest_plugin`, loaded by the root conftest when `TODOIMPL_DEPS_DIR` is set): each xdist worker
writes `worker-<pid>.json` ({test file: [units]}) into that dir at the end of the session.

Subprocesses (turn hosts, gate hosts, scripts: every Python the venv starts): the venv's `todoimpl_deps.pth`
calls `boot()`, which looks for `<venv>/todoimpl-deps/current-<pid>` of an ancestor process (the worker writes
"<run dir>\\n<test file>" there while a test file runs). Found, the process appends its units to
`<run dir>/sub-<pid>` line by line, so a killed host keeps what it ran. Not found (the live server, a plain
pytest run), boot returns after one directory check. A server-launched host gets a replaced env, so the switch
cannot travel as an env var.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

DIR_VAR = "TODOIMPL_DEPS_DIR"
TOOL = 4  # a free sys.monitoring tool id (0 debugger, 1 coverage, 2 profiler, 5 optimizer)
OPTIMIZED = 0x0001  # CO_OPTIMIZED: a function body, not a module or class body
MARKERS = "todoimpl-deps"  # under sys.prefix: one current-<pid> file per recording worker
PTH = "todoimpl_deps.pth"


def unit(qualname: str, flags: int) -> str:
    """Return the unit a code object belongs to: its outermost function or method, or `<module>`."""
    if not flags & OPTIMIZED:
        return "<module>"
    return qualname.split(".<locals>", 1)[0]


def _root() -> str:
    """Return the worktree the venv belongs to, with a trailing slash."""
    return str(Path(sys.prefix).resolve().parent) + os.sep


def _start(record: Any) -> None:
    """Register the PY_START callback that hands each first-seen code object to `record`."""
    mon = sys.monitoring
    try:
        mon.use_tool_id(TOOL, "todoimpl-deps")
    except ValueError:
        return  # another tool holds the id: record nothing rather than fail the run
    disable = mon.DISABLE
    root = _root()

    def on_start(code: Any, _offset: int) -> Any:
        name = code.co_filename
        if name.startswith(root) and name[len(root) : len(root) + 1] != ".":  # .venv: not the repo's code
            record(name[len(root) :], unit(code.co_qualname, code.co_flags))
        return disable

    mon.register_callback(TOOL, mon.events.PY_START, on_start)
    mon.set_events(TOOL, mon.events.PY_START)


# --- subprocesses -------------------------------------------------------------------------------------------------


def _ancestors() -> list[int]:
    """Return this process's ancestor pids, nearest first."""
    pids = []
    pid = os.getppid()
    while pid > 1 and len(pids) < 32:
        pids.append(pid)
        try:
            with open(f"/proc/{pid}/stat", encoding="utf-8") as stat:
                pid = int(stat.read().rsplit(")", 1)[1].split()[1])
        except OSError, ValueError, IndexError:
            break
    return pids


def boot() -> None:
    """Record this process's units when an ancestor is a recording test worker; else return at once."""
    markers = os.path.join(sys.prefix, MARKERS)
    if not os.path.isdir(markers):
        return
    for pid in _ancestors():
        try:
            with open(os.path.join(markers, f"current-{pid}"), encoding="utf-8") as marker:
                run_dir, test = marker.read().split("\n", 1)
        except OSError, ValueError:
            continue
        break
    else:
        return
    try:
        fd = os.open(
            os.path.join(run_dir, f"sub-{os.getpid()}-{time.time_ns()}"),
            os.O_WRONLY | os.O_CREAT | os.O_APPEND,
            0o644,
        )
    except OSError:
        return
    os.write(fd, f"{test.strip()}\n".encode())
    seen: set[tuple[str, str]] = set()

    def record(path: str, name: str) -> None:
        if (path, name) not in seen:
            seen.add((path, name))
            os.write(fd, f"{path}::{name}\n".encode())

    _start(record)


# --- the pytest plugin (xdist workers and plain runs) ---------------------------------------------------------------


class Recorder:
    """Collect the units each test file runs in this process and write them when the session ends."""

    def __init__(self, run_dir: Path) -> None:
        self.run_dir = run_dir
        self.units: dict[str, set[str]] = {}
        self.current: set[str] = set()
        self.current_file = ""
        self.markers = Path(sys.prefix) / MARKERS
        self.marker = self.markers / f"current-{os.getpid()}"
        self.root = Path(_root())
        _start(self._record)

    def _record(self, path: str, name: str) -> None:
        self.current.add(f"{path}::{name}")

    def switch(self, path: Path) -> None:
        """Attribute what runs from now on to test file `path`, re-arming every code object for it."""
        try:
            rel = str(path.resolve().relative_to(self.root))
        except ValueError:
            return
        if rel == self.current_file:
            return
        self.current_file = rel
        self.current = self.units.setdefault(rel, set())
        self.markers.mkdir(exist_ok=True)
        tmp = self.marker.with_suffix(".tmp")
        tmp.write_text(f"{self.run_dir}\n{rel}")
        tmp.replace(self.marker)
        sys.monitoring.restart_events()

    def finish(self) -> None:
        """Write this process's record and drop its marker."""
        self.marker.unlink(missing_ok=True)
        try:
            self.markers.rmdir()  # the last worker out: subprocesses stop looking
        except OSError:
            pass
        data = {test: sorted(units) for test, units in self.units.items()}
        out = self.run_dir / f"worker-{os.getpid()}-{time.time_ns()}.json"
        out.write_text(json.dumps(data, separators=(",", ":")))


class Plugin:
    """pytest hooks: switch the recorder per test file (while it is collected and while its tests run)."""

    def __init__(self, recorder: Recorder) -> None:
        self.recorder = recorder

    def pytest_collectstart(self, collector: Any) -> None:
        path = getattr(collector, "path", None)
        if path is not None and path.suffix == ".py":
            self.recorder.switch(path)

    def pytest_runtest_setup(self, item: Any) -> None:
        self.recorder.switch(item.path)

    def pytest_sessionfinish(self) -> None:
        self.recorder.finish()


def plugin() -> Plugin | None:
    """Return the plugin when this run records (`TODOIMPL_DEPS_DIR` set), else None."""
    run_dir = os.environ.get(DIR_VAR)
    if not run_dir:
        return None
    Path(run_dir).mkdir(parents=True, exist_ok=True)
    return Plugin(Recorder(Path(run_dir)))


def install_pth() -> Path:
    """Write the venv's .pth hook that calls `boot()` in every Python the venv starts (idempotent)."""
    import sysconfig  # noqa: PLC0415 - only the installer needs it

    site = Path(sysconfig.get_paths()["purelib"])
    script = Path(__file__).resolve()
    line = (
        "import os, sys; os.path.isdir(os.path.join(sys.prefix, 'todoimpl-deps')) and "
        f"exec(compile(open({str(script)!r}).read(), {str(script)!r}, 'exec'), "
        "{'__name__': 'todoimpl_deps_boot'}) or None\n"
    )
    pth = site / PTH
    if not pth.is_file() or pth.read_text() != line:
        pth.write_text(line)
    return pth


def merge(run_dir: Path) -> dict[str, set[str]]:
    """Return {test file: units} from every worker and subprocess record in `run_dir`."""
    found: dict[str, set[str]] = {}
    for path in run_dir.glob("worker-*.json"):
        for test, units in json.loads(path.read_text()).items():
            found.setdefault(test, set()).update(units)
    for path in run_dir.glob("sub-*"):
        lines = path.read_text(errors="replace").splitlines()
        if lines:
            found.setdefault(lines[0], set()).update(line for line in lines[1:] if "::" in line)
    return found


if __name__ == "todoimpl_deps_boot":
    boot()
elif __name__ == "__main__":
    print(install_pth())
