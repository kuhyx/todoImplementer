"""Build one headless `claude -p` turn (argv, env, cwd); `launch` starts it, `kill_tree` ends a child tree."""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import buildlock, buildqueue, symindex, userbase, venvless

# Every card role runs Sonnet 5.5 at high effort unpinned (kuhy, 2026-11-27: "default model should be SONNET,
# NOT opus"; Opus is a conscious pick in the model picker). T2615; T2471 had set Opus.
ROLE_MODELS = {
    "spec": "sonnet",
    "plan": "sonnet",
    "manager": "sonnet",  # umbrella rounds: runs the free workers
    "implement": "sonnet",
    "live_check": "sonnet",  # verify-and-report work: its own fresh session, seeded from the handoff
    "classify": "haiku",
}
# Sessions load kuhy's real ~/.claude allow rules, which permit pushing; only the Ship click may push.
DENY_ALWAYS = ("Bash(git push:*)", "Bash(git push *)")
DENY_READONLY = ("Edit", "Write", "NotebookEdit")
KEY_VAR = "ANTHROPIC_API_KEY"
# defers all but Bash/Read/Edit/Write/ToolSearch, so a turn's first request is the same ~2,540 tokens
# as theirs. MCP ones: --mcp-config.
# First-call context a board turn never uses: auto memory lives per cwd, so a worktree's dies with it,
# and the git status snapshot is one `git status` away. CLAUDE.md is not loaded (~1,660 tokens a turn;
# kuhy's trial, 2026-11-28: the session reads the file when it needs it, the server still reads its
# deploy line), and the billing line at the top of the system prompt is dropped.
LEAN_ENV = {
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS": "1",
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    "CLAUDE_CODE_ATTRIBUTION_HEADER": "0",
}
# Prompt cache writes live 5 minutes, not the plan's default hour (1h writes bill 2x input, 5m ones 1.25x).
# Token round 2026-12-11: kuhy's own sessions have had it since 2026-12-04 (~/.claude settings.json env),
# but a board turn reads no user settings and still wrote 1h caches (32M tokens, 12-06..12-12). Replay of
# the board's turns of 12-05..12-12: $63 saved on writes, $28 lost on the 205 calls that came 5-60 min
# after the one before; net -$35. Undo: drop the two keys.
CACHE_ENV = {"CLAUDE_CODE_PROMPT_CACHE_TTL": "5m", "CLAUDE_CODE_SUBAGENT_PROMPT_CACHE_TTL": "5m"}


BG_WAIT_VAR = "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"  # 0: headless claude waits for background subagents


@dataclass(frozen=True)
class Invocation:
    """argv, environment and cwd of one turn; `route` is plan (the `claude` CLI) or credits (Agent SDK)."""

    argv: tuple[str, ...]
    env: dict[str, str]
    cwd: Path
    notes: tuple[str, ...] = ()
    route: str = "plan"
    peer: bool = False  # the host feeds the prompt and peer messages on stdin (runner/peerpipe.py)


def claude_bin() -> str:
    """`$TODOIMPL_CLAUDE`, else `claude` on PATH, else ~/.local/bin/claude (a systemd PATH may lack it)."""
    found = os.environ.get("TODOIMPL_CLAUDE") or shutil.which("claude")
    return found or str(Path.home() / ".local" / "bin" / "claude")


def model_for(role: str) -> str:  # noqa: D103
    return os.environ.get("TODOIMPL_MODEL") or ROLE_MODELS[role]


def turn_env(worktree: Path) -> dict[str, str]:
    """Return the env of a turn in `worktree`; a `run_job` unit (runner/jobs.py) gets the same one.

    Each turn is a new process: one owner per card keeps its phone test slot across turns. The plan route
    never carries the API key (it would take precedence over the plan's login); the credit route adds it.
    Builds queue on one machine-wide lock (buildlock.py); a turn never starts out holding it.
    A worker's `python3` is the system one, never the server's venv (T2500).
    """
    env = {k: v for k, v in venvless.strip(os.environ).items() if k not in {KEY_VAR, buildlock.HELD_VAR}}
    buildqueue.refresh(worktree.parent)  # the card's priority orders its builds (T2683)
    return env | {
        "PATH": f"{symindex.BIN}{os.pathsep}{env.get('PATH', '')}",  # `sym` (scripts/bin)
        "CLAUDE_AUTO_CONTINUE": "0",
        **LEAN_ENV,
        **CACHE_ENV,
        BG_WAIT_VAR: "0",
        "PHONE_LEASE_OWNER": f"todoimpl:{worktree.parent.name}",
        **buildlock.turn_env(worktree.parent.name),
        **userbase.turn_env(worktree.parent, env),  # pip never writes to kuhy's user site (T2495)
    }


def _signal_group(pgid: int, sig: signal.Signals) -> None:
    with contextlib.suppress(ProcessLookupError):
        os.killpg(pgid, sig)


def kill_tree(proc: subprocess.Popen[Any], grace: float = 3.0) -> None:
    """SIGTERM the process group, give it `grace` seconds, then SIGKILL whatever is left."""
    _signal_group(proc.pid, signal.SIGTERM)
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(timeout=grace)
    _signal_group(proc.pid, signal.SIGKILL)
    proc.wait()
