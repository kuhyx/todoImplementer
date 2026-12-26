"""What a fresh board worktree needs before its gate (deps), and the tokenless fixes the runner applies.

Setup installs the locked deps the gate needs, from the local stores when it can (`pnpm --prefer-offline`,
`npm ci --prefer-offline`, `uv sync --frozen`). An npm repo got none until ticket 6e339f13: margin-call's
`npm run test` ended 127, `vitest: command not found`. Autofixes are the repo's own formatters and fixers,
picked from its config: ruff (`[tool.ruff]` or `ruff.toml`), and eslint and prettier on exactly the paths the
repo's own `package.json` scripts run them on (T2550: `eslint .` crashed on a repo that lints `src` only). A
fixer that finds errors it cannot fix exits 0 here (the gate reports them); only a crash makes an autofix red.
"""

from __future__ import annotations

import json
import re
import shlex
from typing import TYPE_CHECKING

from todoimpl.runner.worktree import git

if TYPE_CHECKING:
    from pathlib import Path

PNPM_SETUP = "pnpm install --frozen-lockfile --prefer-offline --reporter=silent"
NPM_SETUP = "npm ci --prefer-offline --no-audit --no-fund --loglevel=error"
UV_SETUP = "uv sync --frozen --quiet"
PUB_SETUP = "flutter pub get --enforce-lockfile"
SETUP = (
    ("pnpm-lock.yaml", "setup-pnpm", PNPM_SETUP),
    ("package-lock.json", "setup-npm", NPM_SETUP),
    ("uv.lock", "setup-uv", UV_SETUP),
    ("pubspec.lock", "setup-pub", PUB_SETUP),
)
RUFF_FIX = "{run}ruff check --fix-only --exit-zero --quiet . && {run}ruff format --quiet ."
ESLINT_FIX = (
    "pnpm exec eslint --fix --quiet {args} ; test $? -le 1"  # 1 = errors left for the gate, 2 = a crash
)
PRETTIER_FIX = "pnpm exec prettier --write --log-level warn {args}"
# `<tool> <args>` up to the next `&&`, `||`, `;` or `|` of a package.json script
CALL = r"(?:^|[;&|]\s*)(?:(?:pnpm exec|pnpm|npx)\s+)?{tool}\s+([^;&|]+)"
CHECK_FLAGS = re.compile(r"(?:^|\s)(?:--check|-c|--list-different|-l)(?=\s|$)")


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError, UnicodeDecodeError:
        return ""


def locked(wt: Path, lockfile: str) -> list[str]:
    """Return the dirs, relative to `wt`, that hold `lockfile`: the root first, then its direct subdirs.

    One the repo gitignores does not count (ticket 571a2854, draft-studio's `flutter/pubspec.lock`): an
    earlier gate run wrote it, `git clean -fd` keeps it across visits, and once `pubspec.yaml` moves on,
    `--enforce-lockfile` exits 65 on a lock nobody committed.
    """
    root = ["."] if (wt / lockfile).is_file() else []
    subdirs = sorted(p.parent.name for p in wt.glob(f"*/{lockfile}") if not p.parent.name.startswith("."))
    return [rel for rel in root + subdirs if not _ignored(wt, f"{rel}/{lockfile}")]


def _ignored(wt: Path, path: str) -> bool:
    """Say whether git ignores `path`: never a tracked file, and nothing outside a git repo (exit 128)."""
    return git(wt, "check-ignore", "-q", "--", path, check=False).returncode == 0


def in_dir(rel: str, command: str) -> str:
    """Return `command` run in `rel` (the worktree root needs no `cd`)."""
    return command if rel == "." else f"cd {shlex.quote(rel)} && {command}"


def sdk(wt: Path, rel: str, command: str) -> str:
    """Return `command` with its `flutter` run as `fvm flutter` when `.fvmrc` is in `rel` or at the root.

    The repo pins its Flutter there (tutor: 3.47.9 in `app/.fvmrc`), and one `pubspec.lock` cannot satisfy
    both that and the bare `flutter` on PATH (another SDK): `--enforce-lockfile` exits 65 (ticket 93a00220).
    """
    pinned = (wt / rel / ".fvmrc").is_file() or (wt / ".fvmrc").is_file()
    return f"fvm {command}" if pinned and command.startswith("flutter ") else command


def setup(wt: Path) -> list[tuple[str, str]]:
    """Return the dep installs the worktree's lockfiles ask for, as (step name, command).

    Every lockfile at the root or one dir down counts (an app's `app/pubspec.lock`, a `web/pnpm-lock.yaml`)
    unless git ignores it: installing them fills the shared stores (pnpm store, uv cache, pub cache), so the
    next turn's installs run offline (DOCS-nolimit.md #9). A `flutter` command runs as `fvm flutter` where the
    repo pins its SDK (`sdk`).
    """
    found = []
    for lockfile, name, command in SETUP:
        found += [
            (name if rel == "." else f"{name}-{rel}", in_dir(rel, sdk(wt, rel, command)))
            for rel in locked(wt, lockfile)
        ]
    return found


def autofix(wt: Path) -> list[tuple[str, str]]:
    """Return the repo's own fixers, as (step name, command)."""
    found = []
    if "[tool.ruff" in _text(wt / "pyproject.toml") or (wt / "ruff.toml").is_file():
        run = "uv run --frozen " if (wt / "uv.lock").is_file() else ""
        found.append(("fix-ruff", RUFF_FIX.format(run=run)))
    if (wt / "pnpm-lock.yaml").is_file():
        scripts = _scripts(wt)
        if (args := _args(scripts, "eslint")) is not None:
            found.append(("fix-eslint", ESLINT_FIX.format(args=args)))
        if (args := _args(scripts, "prettier")) is not None:
            found.append(("fix-prettier", PRETTIER_FIX.format(args=CHECK_FLAGS.sub("", args).strip())))
    return found


def _scripts(wt: Path) -> list[str]:
    """Return the command strings of `package.json` `scripts`; none when it is missing or malformed."""
    try:
        data = json.loads(_text(wt / "package.json"))
    except ValueError:
        return []
    scripts = data.get("scripts") if isinstance(data, dict) else None
    return [v for v in scripts.values() if isinstance(v, str)] if isinstance(scripts, dict) else []


def _args(scripts: list[str], tool: str) -> str | None:
    """Return the arguments of the first script call of `tool`, None when no script runs it."""
    pattern = re.compile(CALL.format(tool=tool))
    hits = (pattern.search(script) for script in scripts)
    return next((hit.group(1).strip() for hit in hits if hit is not None), None)
