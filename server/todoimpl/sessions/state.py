"""``GET /api/sessions/state``: what each open manual session left running outside it, with no model tokens.

Facts come from the transcript (`activity.py`, read incrementally); the live state of each fact is asked of the
box once per request, in parallel, each probe with a short timeout: ``systemctl --user show`` for the units the
session started, ``gh run list --commit <full sha>`` for the commits it pushed, ``/proc/*/fd`` for the output file
of a background job nothing announced the end of. A probe that fails is ``unknown``, never an error of the route.
Finished answers (a unit that stopped, a run that completed) are kept for good; pending ones are asked again.
Every state word is chosen here, the page only draws it.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING, Any

from todoimpl.sessions import activity, origin

if TYPE_CHECKING:
    from collections.abc import Callable

    from todoimpl.sessions.commands import CommandRunner
    from todoimpl.sessions.parse import Session

__all__ = ["WINDOW_DAYS", "StateCache", "open_output_files"]

WINDOW_DAYS = 14
PROBE_TIMEOUT = 5.0
FRESH_OUTPUT_SECONDS = 120.0
_WORKERS = 6
_FULL_SHA = re.compile(r"[0-9a-f]{40}")
_ENDED = {"completed": "done", "failed": "failed", "killed": "killed", "stopped": "killed"}
_BAD = frozenset({"failure", "timed_out", "startup_failure", "cancelled", "action_required"})
_UNITS_KEPT = 10
_PUSHES_KEPT = 3


def open_output_files() -> set[str]:
    """Return every file path some process of this user holds open (`/proc/*/fd`), one scan per request."""
    held: set[str] = set()
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        fd_dir = f"/proc/{pid}/fd"
        try:
            for fd in os.listdir(fd_dir):
                try:
                    held.add(os.readlink(f"{fd_dir}/{fd}"))
                except OSError:
                    continue
        except OSError:
            continue
    return held


def _job_state(job: activity.Job, held: Callable[[], set[str]], now: float) -> str:
    if job.ended is not None:
        return _ENDED.get(job.ended, job.ended)
    if job.output and job.output in held():
        return "running"
    try:
        age = now - Path(job.output).stat().st_mtime
    except OSError:
        return "stopped"
    return "running" if age < FRESH_OUTPUT_SECONDS else "stopped"


def _unit_state(block: dict[str, str]) -> str:
    if block.get("LoadState") == "not-found":
        return "stopped"  # a transient unit that ended is collected: not found
    active = block.get("ActiveState", "")
    if active == "active":
        return "running"
    if active in {"activating", "reloading"}:
        return "running"
    if active == "failed" or block.get("Result", "success") not in {"success", ""}:
        return "failed"
    return "stopped"


def _parse_show(stdout: str) -> dict[str, dict[str, str]]:
    """Split `systemctl show` output (blocks of KEY=VALUE separated by blank lines) by unit Id."""
    out: dict[str, dict[str, str]] = {}
    for chunk in stdout.strip().split("\n\n"):
        block = dict(line.split("=", 1) for line in chunk.splitlines() if "=" in line)
        if block.get("Id"):
            out[block["Id"]] = block
    return out


def _run_state(runs: list[dict[str, Any]]) -> str:
    if not runs:
        return "none"
    if any(str(r.get("conclusion") or "") in _BAD for r in runs):
        return "failure"
    if any(r.get("status") != "completed" for r in runs):
        return "pending"
    return "success"


class StateCache:
    """Process-wide memory of finished answers; the transcript facts live in `activity.Reader`."""

    def __init__(self, reader: activity.Reader | None = None) -> None:
        """Start empty."""
        self.reader = reader or activity.Reader()
        self._units: dict[str, str] = {}
        self._runs: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self._full: dict[tuple[str, str, str], str] = {}
        self._lock = threading.Lock()
        self.probes = 0
        self.held: Callable[[], set[str]] = open_output_files

    # -- probes ---------------------------------------------------------------------------------------------

    def _run(self, runner: CommandRunner, argv: tuple[str, ...]) -> Any:
        with self._lock:
            self.probes += 1
        return runner.run(argv, timeout=PROBE_TIMEOUT)

    def _units_now(self, runner: CommandRunner, names: set[str]) -> dict[str, str]:
        """Return `unit -> state` for these names: cached finals, else one `systemctl --user show` for all."""
        with self._lock:
            out = {n: self._units[n] for n in names if n in self._units}
        ask = sorted(names - out.keys())
        if not ask:
            return out
        result = self._run(
            runner, ("systemctl", "--user", "show", *ask, "-p", "Id,LoadState,ActiveState,SubState,Result")
        )
        if not result.ok:
            return out | dict.fromkeys(ask, "unknown")
        shown = _parse_show(result.stdout)
        for name in ask:
            block = shown.get(name) or shown.get(name if "." in name else f"{name}.service")
            if block is None:
                out[name] = "unknown"
                continue
            out[name] = _unit_state(block)
            if out[name] != "running":
                with self._lock:
                    self._units[name] = out[name]
        return out

    def _full_sha(self, runner: CommandRunner, push: activity.Push, repo: str | None) -> str | None:
        if _FULL_SHA.fullmatch(push.sha):
            return push.sha
        key = (push.cwd, push.sha, push.branch)
        with self._lock:
            if key in self._full:
                return self._full[key]
        rev = push.sha or push.branch
        found = self._run(runner, ("git", "-C", push.cwd, "rev-parse", "--verify", f"{rev}^{{commit}}"))
        full = found.stdout.strip() if found.ok else ""
        if not _FULL_SHA.fullmatch(full) and repo and push.sha:
            api = self._run(runner, ("gh", "api", f"repos/{repo}/commits/{push.sha}", "--jq", ".sha"))
            full = api.stdout.strip() if api.ok else ""
        if not _FULL_SHA.fullmatch(full):
            return None
        with self._lock:
            self._full[key] = full
        return full

    def _ci(self, runner: CommandRunner, push: activity.Push) -> dict[str, Any]:
        """Return one CI row for a push: its (full) sha, the runs of that sha, their state."""
        row: dict[str, Any] = {
            "sha": push.sha,
            "branch": push.branch,
            "repo": push.repo or "",
            "state": "unknown",
            "runs": [],
        }
        try:
            repo = push.repo or origin.CACHE.repo(runner, push.cwd)
            full = self._full_sha(runner, push, repo)
            if full is None or repo is None:
                return row
            row.update(sha=full, repo=repo)
            with self._lock:
                runs = self._runs.get((repo, full))
            if runs is None:
                argv = (
                    "gh",
                    "run",
                    "list",
                    "--commit",
                    full,
                    "--repo",
                    repo,
                    "--json",
                    "databaseId,name,status,conclusion,url",
                    "--limit",
                    "20",
                )
                result = self._run(runner, argv)
                if not result.ok:
                    return row
                runs = _runs(result.stdout)
                if runs and all(r.get("status") == "completed" for r in runs):
                    with self._lock:
                        self._runs[(repo, full)] = runs
            row.update(runs=runs, state=_run_state(runs))
        except Exception:  # a failed probe is `unknown`, never an error of the route  # noqa: BLE001
            row["state"] = "unknown"
        return row

    # -- the answer -----------------------------------------------------------------------------------------

    def compute(self, runner: CommandRunner, sessions: list[Session]) -> dict[str, Any]:
        """Return `{"state": {id: {...}}, ...}` for the given (open, recent) sessions."""
        started = time.perf_counter()
        before = self.probes
        self.reader.forget_except({s.path for s in sessions})
        facts = {s.id: self.reader.facts(Path(s.path)) for s in sessions}
        now = time.time()
        held: set[str] | None = None

        def held_now() -> set[str]:
            nonlocal held
            if held is None:
                held = self.held()
            return held

        jobs = {i: [(j, _job_state(j, held_now, now)) for j in f.jobs.values()] for i, f in facts.items()}
        unit_names = {n for f in facts.values() for n in list(f.units)[-_UNITS_KEPT:]}
        pushes = {i: _unique(f.pushes)[-_PUSHES_KEPT:] for i, f in facts.items()}
        with ThreadPoolExecutor(max_workers=_WORKERS) as pool:
            unit_future = pool.submit(self._units_now, runner, unit_names) if unit_names else None
            ci_futures = {i: [pool.submit(self._ci, runner, p) for p in ps] for i, ps in pushes.items()}
            units = unit_future.result() if unit_future else {}
            ci = {i: [f.result() for f in fs] for i, fs in ci_futures.items()}
        state = {i: _entry(f, jobs[i], units, ci[i]) for i, f in facts.items()}
        return {
            "state": {i: s for i, s in state.items() if s is not None},
            "scan_ms": round((time.perf_counter() - started) * 1000, 1),
            "probes": self.probes - before,
            "read_bytes": self.reader.bytes_read,
        }


def _runs(stdout: str) -> list[dict[str, Any]]:
    try:
        data = json.loads(stdout or "[]")
    except ValueError:
        return []
    return [
        {
            "name": str(r.get("name", "")),
            "status": str(r.get("status", "")),
            "conclusion": str(r.get("conclusion") or ""),
            "url": str(r.get("url", "")),
        }
        for r in data
        if isinstance(r, dict)
    ]


def _unique(pushes: list[activity.Push]) -> list[activity.Push]:
    seen: dict[tuple[str, str], activity.Push] = {}
    for p in pushes:
        seen[(p.sha, p.branch)] = p
    return list(seen.values())


def _entry(
    facts: activity.Facts,
    jobs: list[tuple[activity.Job, str]],
    units: dict[str, str],
    ci: list[dict[str, Any]],
) -> dict[str, Any] | None:
    unit_rows = [{"name": n, "state": units.get(n, "unknown")} for n in list(facts.units)[-_UNITS_KEPT:]]
    job_rows = [{"id": j.id, "command": j.command, "state": s, "ts": j.ts} for j, s in jobs]
    errors = [
        {"kind": e.kind, "text": e.text, "tool": e.tool, "ts": e.ts} for e in facts.errors if not e.fixed
    ]
    if not (unit_rows or job_rows or ci or errors):
        return None
    running = sum(r["state"] == "running" for r in unit_rows + job_rows)
    ci_state = ci[-1]["state"] if ci else "none"
    return {
        "jobs": job_rows,
        "units": unit_rows,
        "ci": ci,
        "errors": errors,
        "running": running,
        "ci_state": ci_state,
        "error_count": len(errors),
    }
