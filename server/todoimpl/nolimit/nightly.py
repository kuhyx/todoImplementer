"""The night run: every repo's full tests on this PC, each night (kuhy, 2026-12-24: nothing on GitHub Actions).

`nolimit-nightly.timer` starts it. It visits each repo of the no-limit runner in the same worktree, from
`origin/<default>`, and changes nothing: no autofix, no pin bump, no commit, no push. A repo's command is its
CLAUDE.md `nightly` bullet, else `gate`, else `test`. A repo with the shared gates' scripts also gets the repo
contract, and a website the strict AgentReady check. A repo without the contract script gets the one part of it
that a new app must not miss: its screens are made of the shared parts (`LOOKS`, kuhy 2026-12-25).
A failure becomes a ticket through the errors loop, a green run closes the repo's open ones (`tickets.py`).
Started by hand from a Claude session, every step ends at that session's 60 s cap. Such a step says nothing about
the repo: the visit is `cut`, no ticket is filed or closed, and the repo's last result stays (2026-12-28).

A commit that was green is not tested again for `FRESH` seconds, the repo tested longest ago comes first, and
no visit starts after `BUDGET` seconds, so a short night goes on where the last one stopped.
`SIDE_BY_SIDE` repos are visited at once, so nearly all stand in the build queue together: one after another,
each joined it only when the one before had ended, and 22 repos stood there about ten minutes each (2026-12-24).
A waiting repo takes no memory, but a place in the line. The queue's slots, not this number, say how many heavy steps run.

CLI: `python -m todoimpl.nolimit.nightly [repo ...]`; a named repo is tested now, also when it is fresh.
"""

from __future__ import annotations

import contextlib
import json
import logging
import shlex
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING, Any

from todoimpl import atomic
from todoimpl.board.clone import src_root
from todoimpl.board.state import run_root
from todoimpl.runner import disktmp, scratch, sweep
from todoimpl.runner.checks import pool_env
from todoimpl.runner.files import read_json
from todoimpl.runner.worktree import GitError, git

from . import fixes, repos, steps, tickets, worktree

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

log = logging.getLogger("todoimpl.nolimit.nightly")
FILE = "nolimit-nightly.json"
LIMIT = 45 * 60.0  # one command; a whole app suite waits for the build lock outside of it
BUDGET = 6 * 3600.0  # 23:30 to 05:30: kuhy sleeps from 22:55 to 05:55 (night.py)
FRESH = 7 * 86400.0
SIDE_BY_SIDE = 8  # 24 filled the line: the cards' builds stood behind twenty night checks (2026-12-24)
CAPS = {"CAP_CPU_PCT": "50"}  # memory stays at STEP_ENV's 4G: capped.sh refuses to start anything above it
KEEP = 80
CONTRACT = "scripts/check_repo_contract.sh"
AGENT_READY = "scripts/check_agent_ready.sh"
LOOKS = "utils/repo_contract/component_styles.py"  # under the src root: utils' live checkout, as the shims use
GREEN, RED, CUT = "green", "red", "cut"  # cut: a Claude session's time cap stopped a step
SWEEP_BUDGET = 1800  # seconds; the next night goes on where this one stopped


def commands(repo: repos.Repo, tree: Path) -> list[tuple[str, str]]:
    """Return the repo's night steps as (name, command), read from the tested commit's CLAUDE.md."""
    said = repos.commands_of(repos.claude_md(tree))
    full = said.get("nightly") or said.get("gate") or said.get("test")
    found = [] if full is None else [("nightly", full)]
    if (tree / CONTRACT).is_file():
        found.append(("contract", f"bash {CONTRACT}"))
    elif (looks := src_root() / LOOKS).is_file():
        found.append(("looks", f"python3 {shlex.quote(str(looks))}"))
    if (tree / AGENT_READY).is_file():
        found.append(("agent-ready", f"bash {AGENT_READY} --strict --install"))
    return found


def _missed(repo: repos.Repo, done: steps.Step, now: float) -> str:
    """File a step that did not pass; one a Claude session's cap stopped is no failure and files nothing."""
    if done.capped:
        log.warning("night run %s: %s stopped at the session's time cap after %g s, not tested: %s",
                    repo.name, done.name, done.seconds, done.command)  # fmt: skip
        return CUT
    if done.stopped:
        log.warning("night run %s: %s was stopped from outside (exit %s), not tested: %s",
                    repo.name, done.name, done.exit_code, done.command)  # fmt: skip
        return CUT
    tickets.red(repo, done, now)
    return RED


def visit(repo: repos.Repo, now: float, tree: worktree.Tree) -> str:
    """Run every night step of `repo`, also after a red one; file what failed and return the result."""
    env = {**CAPS, **pool_env(tree.path)}  # its own 4 GiB: side by side they OOM-killed each other
    missed = set[str]()
    for name, command in fixes.setup(tree.path):
        done = steps.run(name, command, tree.path, env, LIMIT, KEEP)
        if not done.passed:
            return _missed(repo, done, now)
    for name, command in commands(repo, tree.path):
        done = steps.run(name, command, tree.path, env, LIMIT, KEEP)
        if not done.passed:
            missed.add(_missed(repo, done, now))
    if missed:
        return RED if RED in missed else CUT
    tickets.resolve(repo)
    return GREEN


def due(found: list[repos.Repo], seen: dict[str, Any]) -> list[repos.Repo]:
    """Return the repos in the order the night tests them: the one tested longest ago first."""
    return sorted(found, key=lambda repo: (seen.get(repo.name, {}).get("at", 0.0), repo.name))


def _one(root: Path, repo: repos.Repo, now: float, *, force: bool) -> str | None:
    """Test one repo and record it; None when its newest commit is known to be green."""
    last = _load(root).get(repo.name, {})
    with worktree.exclusive(repo.name):
        try:
            tree = worktree.prepare(repo, now)
            sha = git(tree.path, "rev-parse", "HEAD").stdout.strip()
            fresh = last.get("sha") == sha and last.get("result") == GREEN and now - last["at"] < FRESH
            if fresh and not force:
                scratch.drop_output(tree.path)  # what a daytime tick built
                return None
            result = visit(repo, now, tree)
            worktree.discard(tree)
            scratch.drop_output(tree.path)
            if result == CUT:
                return result
        except GitError as exc:
            tickets.red(repo, steps.failed("git", "git fetch/worktree", str(exc)), now)
            sha, result = "", RED
    with worktree.exclusive():
        seen = {**_load(root), repo.name: {"sha": sha, "result": result, "at": now}}
        atomic.write_text(root / FILE, json.dumps(seen, indent=2, sort_keys=True) + "\n")
    return result


def _load(root: Path) -> dict[str, Any]:
    data = read_json(root / FILE)
    return data if isinstance(data, dict) else {}


def run(
    root: Path,
    names: Sequence[str] = (),
    clock: Callable[[], float] = time.time,
    side_by_side: int = SIDE_BY_SIDE,
) -> dict[str, str]:
    """Test the named repos, else every one that is due within the budget; return what each gave."""
    began, results = clock(), dict[str, str]()
    found = repos.discover(src_root())
    if names:
        found = [repo for repo in found if repo.name in names]
    root.mkdir(parents=True, exist_ok=True)

    def test(repo: repos.Repo) -> None:
        if clock() - began > BUDGET:
            log.info("night run %s: out of time, it is first tomorrow", repo.name)
            return
        try:
            result = _one(root, repo, clock(), force=bool(names))
        except Exception:
            log.exception("night run %s failed", repo.name)  # one broken repo must not end the night
            return
        if result is not None:
            results[repo.name] = result
            log.info("night run %s: %s", repo.name, result)

    with ThreadPoolExecutor(side_by_side) as pool:
        list(pool.map(test, due(found, _load(root))))
    return results


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI; print each repo's result as JSON. A red repo is a ticket, not a failed unit."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    disktmp.apply()  # before any child: /tmp is RAM, and its files count against a step's 4 GiB
    names = sys.argv[1:] if argv is None else argv
    if not names:
        _free_runs()
    print(json.dumps(run(run_root(), names)))
    return 0


def _free_runs() -> None:
    """Free the disk of the runs that rest (`runner/sweep.py`); stdout is the results' alone."""
    try:
        with contextlib.redirect_stdout(sys.stderr):
            sweep.main(["--apply", "--budget", str(SWEEP_BUDGET), "--root", str(run_root())])
    except Exception:
        log.exception("the nightly sweep of the runs failed")


if __name__ == "__main__":
    sys.exit(main())
