"""Build one headless `claude -p` turn (argv, env, cwd); `launch` starts it, `kill_tree` ends a child tree."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import signal
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from todoimpl.newtask import images

from . import buildlock, buildqueue, mcpconf, policy, symindex, userbase, venvless, waitdeny

# Every card role runs Sonnet 5.5 at high effort unpinned (kuhy, 2026-11-27: "default model should be SONNET,
# NOT opus"; Opus is a conscious pick in the model picker). T2615; T2471 had set Opus.
ROLE_MODELS = {
    "spec": "sonnet",
    "plan": "sonnet",
    "manager": "sonnet",  # umbrella rounds: runs the free workers
    "closing": "sonnet",
    "implement": "sonnet",
    "live_check": "sonnet",  # verify-and-report work: its own fresh session, seeded from the handoff
    "classify": "haiku",
}
# Default reasoning effort per role: high (kuhy, 2026-11-21); the classifier is plain extraction.
# `--effort` is in claude 2.1.322.
ROLE_EFFORT = {
    "spec": "high", "plan": "high", "manager": "high", "closing": "high", "implement": "high",
    "live_check": "high", "classify": "low",
}  # fmt: skip
# Sessions load kuhy's real ~/.claude allow rules, which permit pushing; only the Ship click may push.
DENY_ALWAYS = ("Bash(git push:*)", "Bash(git push *)")
DENY_READONLY = ("Edit", "Write", "NotebookEdit")
# Waiting costs tokens (13% of a day's spend): builds, suites, deploys and APK builds go through `run_job`
# (runner/jobs.py), and the turn ends. `waitdeny.rules` stays under a loose session policy: no safety rule.
BYPASS = "bypassPermissions"  # the mode whose turns reach every path without --add-dir
READONLY_ROLES = frozenset({"classify", "closing"})
KEY_VAR = "ANTHROPIC_API_KEY"
SETTING_SOURCES = "project"  # only the repo's settings, none of ~/.claude (CLAUDE.md is off: LEAN_ENV)
TOOLS = "default"  # Claude Code's default tools, as kuhy's own sessions (2026-12-04): cc_strip_proxy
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


def tools_for(worktree: Path) -> str:  # noqa: ARG001 - every stage: the default set has WebFetch/WebSearch
    """Return the built-in tools of a turn: the same in every stage (research reads URLs with WebFetch)."""
    return TOOLS


PEER_VAR = "TODOIMPL_PEER_STDIN"  # 0: the prompt stays in argv, no peer messages mid-turn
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


@dataclass(frozen=True)
class Options:
    """What a turn is told, whichever route runs it (the CLI argv and the SDK options both come from this)."""

    prompt: str
    model: str
    permission_mode: str
    add_dirs: tuple[str, ...]
    resume: str | None
    allow: tuple[str, ...]
    deny: tuple[str, ...]
    settings: str
    env: dict[str, str]
    cwd: Path
    notes: tuple[str, ...]
    effort: str = "medium"
    mcp_servers: dict[str, Any] = field(default_factory=dict)  # strict: only these start (mcpconf.py)


def claude_bin() -> str:
    """`$TODOIMPL_CLAUDE`, else `claude` on PATH, else ~/.local/bin/claude (a systemd PATH may lack it)."""
    found = os.environ.get("TODOIMPL_CLAUDE") or shutil.which("claude")
    return found or str(Path.home() / ".local" / "bin" / "claude")


def model_for(role: str) -> str:  # noqa: D103
    return os.environ.get("TODOIMPL_MODEL") or ROLE_MODELS[role]


def effort_for(role: str, effort: str | None = None) -> str:
    """Return the effort of a turn: the one asked for, else the role's default."""
    return effort or ROLE_EFFORT[role]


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


def options(  # noqa: PLR0913, PLR0917 - one set of turn options, built in one place
    role: str,
    prompt: str,
    worktree: Path,
    resume: str | None = None,
    extra_dirs: tuple[Path, ...] = (),
    allow: tuple[str, ...] = (),
    model: str | None = None,
    effort: str | None = None,
) -> Options:
    """Return what a turn is given; `allow` = learned allow rules, kuhy's session policy loosens the rest."""
    pol = policy.load()
    deny = (DENY_ALWAYS if pol.deny is None else pol.deny) + (DENY_READONLY if role in READONLY_ROLES else ())
    deny += policy.src_deny_for(worktree)  # kuhy's checkouts, even with a loose policy (T2515)
    env = turn_env(worktree)
    dirs = (
        ()
        if pol.permission_mode == BYPASS
        else (
            str(worktree),
            *map(str, (*extra_dirs, *images.session_dirs(), policy.shrink_dir())),
            *pol.add_dirs,
        )
    )  # images: the note's; bypass reaches every path, so its turns list none (first-call tokens)
    notes = (pol.warning,) if pol.warning else ()
    servers = mcpconf.servers(worktree)
    peer = mcpconf.PEER in servers
    hooks = policy.turn_settings(hooks_off=pol.disable_hooks, jobs=peer)
    deny += waitdeny.wakeup_rules()  # no timer resumes a board turn, with or without the peer server
    deny += waitdeny.rules() if peer else ()  # without the peer server there is no `run_job` to wait through
    allow = (*allow, *(mcpconf.PEER_ALLOW if peer else ()))
    deny += mcpconf.PEER_DENY if peer else ()  # of the peer server only run_job is offered
    return Options(
        prompt,
        model or model_for(role),
        pol.permission_mode,
        dirs,
        resume,
        allow,
        deny,
        hooks,
        env,
        worktree,
        notes,
        effort_for(role, effort),
        servers,
    )


def build(  # noqa: PLR0913, PLR0917 - one argv, built in one place
    role: str,
    prompt: str,
    worktree: Path,
    resume: str | None = None,
    extra_dirs: tuple[Path, ...] = (),
    allow: tuple[str, ...] = (),
    model: str | None = None,
    effort: str | None = None,
) -> Invocation:
    """Build the plan route: kuhy's full setup but strict MCP (T1986); the prompt goes right after -p."""
    opt = options(role, prompt, worktree, resume, extra_dirs, allow, model, effort)
    argv = [claude_bin(), "-p", prompt, "--model", opt.model, "--output-format", "stream-json", "--verbose"]
    argv += ["--include-partial-messages"]  # a long answer streams lines as it goes (T2452)
    argv += ["--permission-mode", opt.permission_mode]
    argv += ["--add-dir", *opt.add_dirs] if opt.add_dirs else []
    argv += ["--effort", opt.effort]
    argv += ["--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": opt.mcp_servers})]
    # Lean context: no ~/.claude user config, no skills, only the tools a session uses.
    argv += ["--setting-sources", SETTING_SOURCES, "--disable-slash-commands", "--tools", tools_for(worktree)]
    if resume:
        argv += ["--resume", resume]
    argv += ["--settings", opt.settings]
    argv += ["--system-prompt", ""]  # no Claude Code system prompt: the board's prompt says what a turn does
    if opt.allow:
        argv += ["--allowedTools", *opt.allow]
    if opt.deny:
        argv += ["--disallowedTools", *opt.deny]
    peer = os.environ.get(PEER_VAR, "1") != "0"
    return Invocation(tuple(argv), opt.env, worktree, opt.notes, peer=peer)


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
