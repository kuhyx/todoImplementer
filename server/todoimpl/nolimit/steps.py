"""Run one repo command as a no-limit step: capped.sh, a hard 60 s cut, the output's tail kept.

The command runs as `timeout -k 5 60 bash -c <command>` inside `checks.run_capped` (capped.sh, its own process
group, the build lock or light slot first): `timeout` cuts it at 60 s even if the server dies meanwhile, and
`run_capped`'s own wait (10 s later) kills the tree as a backstop. A cut step is `slow`, never red.
Started from a Claude session, capped.sh itself stops the step at that session's 60 s, whatever `limit` says:
exit 143 and its `TIME CAP` message last. That is a cut too, and `capped` tells it from one at `limit`.
Steps run at a cap of their own (`STEP_ENV`: 4 GiB, 20 % CPU, T2618): at capped.sh's 10 % a
kcd2 visit with a bump ran past 60 s.
Each worktree's steps have a memory pool of their own (`checks.pool_env`): in the pool shared by every job
without a session, other jobs' memory counted too, and the kernel killed osm-transit-planner's tests (exit -15, bba2f94b).
A step's PATH is the server's own plus, at its end, the dirs of the tools the runner names (ruff, uv, flutter
in ~/.local/bin from the passwd home; fvm, pnpm, git in /usr/bin): a runner started by hand from a shell
without ~/.local/bin found `ruff` missing (exit 127, tickets 1a1eba56, 301ada93).
The lines above the tail that name a failure are kept too (`named`): `make -k test web` prints the web tests
after the red pytest shard, so the tail showed only green tests and the failing one was lost (aa9ef870).
"""

from __future__ import annotations

import os
import pwd
import re
import shlex
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from todoimpl.nolimit import deskless, lentlibs
from todoimpl.runner import venvless
from todoimpl.runner.checks import pool_env, run_capped

STEP_ENV = {"CAP_MEM": "4G", "CAP_CPU_PCT": "20"}  # a step may need more than capped.sh gives by default

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

LIMIT = 60.0
KILL_AFTER = 5
BACKSTOP = 10.0
TIMEOUT_EXITS = (124, 137)  # `timeout`'s own exit when it cut the command (TERM, then KILL)
TAIL_LINES = 40
CAP_SAID = "TIME CAP: this capped.sh job was killed at "  # capped.sh's last words (time_cap_ladder), 6 lines
CAP_LINES = 10
NO_SLOT = 75  # the build queue's "no slot now, try again" (EX_TEMPFAIL)
STOPPED = (-15, NO_SLOT)  # SIGTERM from outside (a deploy, a stopped unit): no test said anything
LISTED = "== the lister's own lines =="  # between its stderr (the queue's "waiting for build lock") and its stdout
# pytest's summary, vitest's file line, make's own word on the target that failed
NAMES = re.compile(r"FAILED \S|ERROR \S+\.py\b|\s*FAIL\s+\S|make(\[\d+\])?: \*\*\* ")
NAMED_LINES = 40
SYSTEM_DIRS = ("/usr/local/bin", "/usr/bin")


def tool_path(path: str) -> str:
    """Return `path` plus ~/.local/bin (passwd home) and the system bins at its end when missing."""
    home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    have = [p for p in path.split(os.pathsep) if p]
    wanted = (str(home / ".local" / "bin"), *SYSTEM_DIRS)
    return os.pathsep.join([*have, *(d for d in wanted if d not in {h.rstrip("/") for h in have})])


@dataclass(frozen=True)
class Step:
    """One step's outcome; `exit_code` None means it was cut: at the limit, or by a session's cap (`capped`)."""

    name: str
    command: str
    exit_code: int | None
    tail: str
    seconds: float
    capped: bool = False
    named: str = ""  # lines above the tail that name a failure, the last `NAMED_LINES` of them

    @property
    def passed(self) -> bool:
        """Say whether the step exited 0."""
        return self.exit_code == 0

    @property
    def stopped(self) -> bool:
        """Say whether something outside the repo ended the step: it says nothing about the repo."""
        return self.exit_code in STOPPED

    @property
    def slow(self) -> bool:
        """Say whether the step was cut."""
        return self.exit_code is None


def cap_cut(code: int | None, lines: Sequence[str]) -> bool:
    """Say whether capped.sh stopped the step at a Claude session's time cap: its message ends the output."""
    return code != 0 and any(line.startswith(CAP_SAID) for line in lines[-CAP_LINES:])


def wrapped(command: str, limit: float) -> str:
    """Return the command under `timeout`, so the cut holds without the server."""
    return f"timeout -k {KILL_AFTER} {limit:g} bash -c {shlex.quote(command)}"


def listing(command: str) -> str:
    """Return the lister with its stdout last, under `LISTED`: a step's log holds stdout and stderr as one."""
    return f"listed=$({command}\n); code=$?; echo {shlex.quote(LISTED)}; printf '%s\\n' \"$listed\"; exit $code"


def run(  # noqa: PLR0913 - one step's knobs
    name: str,
    command: str,
    cwd: Path,
    env: Mapping[str, str] | None = None,
    limit: float = LIMIT,
    keep: int = TAIL_LINES,
    *,
    lists: bool = False,
) -> Step:
    """Run `command` in `cwd` and return its step (the last `keep` lines); a cut or outlived run is slow.

    `lists`: the command prints commands. A green one's tail is its stdout alone, so a note of the build queue
    is never run as a command (dufs-cloud d52a30df, 2027-01-01).
    """
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as out:
        began = time.monotonic()
        code = run_capped(wrapped(listing(command) if lists else command, limit), cwd, limit + BACKSTOP, out, {**own_pool(cwd), **step_env(env)})
        seconds = time.monotonic() - began
        out.seek(0)
        lines = out.read().splitlines()
    capped = cap_cut(code, lines)
    if capped or (code in TIMEOUT_EXITS and seconds >= limit - 1):
        code = None
    if lists and code == 0 and LISTED in lines:
        lines = lines[lines.index(LISTED) + 1 :]
    named = "\n".join([line for line in lines[:-keep] if NAMES.match(line)][-NAMED_LINES:])
    return Step(name, command, code, "\n".join(lines[-keep:]).strip(), round(seconds, 1), capped, named)


def step_env(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return a step's env: the gate step cap, the tool PATH (the server's minus its venv), what the PC lacks, the caller's."""
    path = tool_path(venvless.strip(os.environ)["PATH"])
    return {**STEP_ENV, "PATH": path, **lentlibs.env(), **deskless.env(path), **(env or {})}


def own_pool(cwd: Path) -> dict[str, str]:
    """Return the env that gives `cwd`'s steps their own 4 GiB; inside a Claude session its pool holds them."""
    return {} if os.environ.get("CLAUDE_CODE_SESSION_ID") else pool_env(cwd)


def failed(name: str, command: str, why: str) -> Step:
    """Return a red step for a git plumbing failure (fetch, worktree add): it ran outside capped.sh."""
    return Step(name, command, 1, why, 0.0)
