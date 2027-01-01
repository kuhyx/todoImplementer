"""One repo's visit: worktree, deps, autofixes, commit, the full gate, then push and deploy or discard.

Order: (1) the board worktree from `origin/<default>`; (2) setup (locked deps); (3) autofixes, committed on
the `nolimit/<date>` branch when they changed anything (the repo's own commit hooks run, never skipped, after
its CLAUDE.md `commit-prep` steps: `prep.py`);
(4) the dependency pins bumped and installed, one more commit (`bump.py`); (5) the full gate, once, on both
commits (T2617); red with a bump: the bump commit is dropped and the base gated again, so a red base files
its own failures and a green one blames the bump; (6) green: the coverage gaps become tickets (`coverage.py`);
(7) push fast-forward to origin's default branch and run the CLAUDE.md deploy, unless `push` is off or
nothing was committed; red: the commits are discarded and each failure is a ticket.
A read-only repo (no gate) runs its `lint` only and never commits.

Before each step `still()` is asked again: False ends the visit at once (`stopped`, a Claude route opened).
A step cut at 60 s ends the visit (`slow`) and files its slow-step ticket. A repo whose gate cannot fit one
60 s step names a CLAUDE.md `gate-steps` command that prints the gate's commands, one per line: each then
runs as its own `gate` step, in order, up to the first that is not green (T2676). A repo with the
gate-stamp tool (`scripts/check_gate_stamp.sh`) gates through the tool's own steps instead (`stamp.py`): the
final push's pre-push hook then finds the pushed tree stamped.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.runner import deployline
from todoimpl.runner.worktree import GitError

from . import bump, coverage, fixes, prep, stamp, status, steps, tickets, worktree

if TYPE_CHECKING:
    from collections.abc import Callable

    from .repos import Repo
    from .worktree import Tree

COMMIT = "git add -A && git commit -q -m 'Apply lint and format autofixes' -m 'No-limit runner.'"
GATE_STEPS = "gate-steps"  # the CLAUDE.md bullet that prints the gate as separate commands (T2676)
DEPLOY_STEPS = "deploy-steps"  # the same for a deploy of more than 60 s (172b9110)
MAX_GATE_STEPS = 100
PUSH = (
    "git fetch -q origin && git merge-base --is-ancestor origin/{base} HEAD && git push -q origin HEAD:{base}"
)


class EndedError(Exception):
    """The visit ends early with `result`."""

    def __init__(self, result: str) -> None:
        """Carry the visit's result."""
        super().__init__(result)
        self.result = result


class Visit:
    """One repo's steps; `run()` returns the result `status` records."""

    def __init__(self, repo: Repo, now: float, still: Callable[[], bool], *, push: bool) -> None:
        """Nothing runs until `run()`."""
        self.repo, self.now, self.still, self.push = repo, now, still, push
        self.red = False

    def step(  # noqa: PLR0913 - one step's knobs
        self, name: str, command: str, tree: Tree, keep: int = steps.TAIL_LINES, *, lists: bool = False
    ) -> steps.Step:
        """Run one step unless a route opened; a cut step ends the visit, a red one files its failures."""
        done = self._quiet(name, command, tree, keep, lists=lists)
        if done.slow:
            tickets.slow(self.repo, done, self.now)
            raise EndedError(status.SLOW)
        if not done.passed:
            tickets.red(self.repo, done, self.now)
            self.red = True
        return done

    def _quiet(  # noqa: PLR0913 - one step's knobs
        self, name: str, command: str, tree: Tree, keep: int = steps.TAIL_LINES, *, lists: bool = False
    ) -> steps.Step:
        """Run one step unless a route opened, filing nothing."""
        if not self.still():
            raise EndedError(status.STOPPED)
        done = steps.run(name, command, tree.path, keep=keep, lists=lists or name in {GATE_STEPS, DEPLOY_STEPS})
        if done.stopped:  # a deploy's SIGTERM, or no build slot: not the repo's fault, the next visit tries again
            raise EndedError(status.STOPPED)
        return done

    def _lister(self, tree: Tree) -> tuple[str, Callable[[list[str]], list[str]]] | None:
        """Return the command that lists the gate's steps and how its lines become commands, or None.

        A repo with the gate-stamp tool gates through its steps, so the push hook finds the tree stamped; else
        a `gate-steps` bullet lists them (T2676).
        """
        if stamp.present(tree.path):
            return stamp.LIST, stamp.commands
        lister = self.repo.commands.get(GATE_STEPS)
        return None if lister is None else (lister, list)

    def _gate_run(self, tree: Tree, gate: str, *, file: bool) -> steps.Step:
        """Run the gate: one step, or each command its lister prints; `file` files tickets (`step`).

        Returns the first step that is not green, else one green step for the whole gate.
        """
        run = self.step if file else self._quiet
        found = self._lister(tree)
        if found is None:
            return run("gate", gate, tree)
        lister, parse = found
        listed = run(GATE_STEPS, lister, tree, MAX_GATE_STEPS)
        if not listed.passed:
            return listed
        commands = parse([line.strip() for line in listed.tail.splitlines() if line.strip()])
        if not commands:
            listed = steps.failed(GATE_STEPS, lister, "it printed no gate commands")
            if file:
                tickets.red(self.repo, listed, self.now)
                self.red = True
            return listed
        seconds = listed.seconds
        for command in commands:
            done = run("gate", command, tree)
            seconds += done.seconds
            if not done.passed:
                return done
        return steps.Step("gate", lister, 0, f"{len(commands)} gate steps green", round(seconds, 1))

    def _gated(self, tree: Tree, gate: str) -> bool:
        """Bump, then gate once; a red run with a bump drops it and gates the base (T2617)."""
        if not self.still() or bump.apply(self.repo, tree, self.now) != bump.COMMITTED:
            return self._gate_run(tree, gate, file=True).passed
        both = self._gate_run(tree, gate, file=False)
        if both.slow:  # a cut run ends the visit the way `step` ends it
            tickets.slow(self.repo, both, self.now)
            raise EndedError(status.SLOW)
        if both.passed:
            return True
        bump.undo(self.repo, tree, self.now)
        base = self._gate_run(tree, gate, file=True).passed
        if base:
            bump.blame(self.repo, both, self.now)
        return base

    def run(self) -> str:
        """Visit the repo; return its result."""
        try:
            return self._visit()
        except EndedError as stop:
            return stop.result
        except GitError as exc:
            tickets.red(self.repo, steps.failed("git", "git fetch/worktree", str(exc)), self.now)
            return status.RED

    def _visit(self) -> str:
        if not self.still():
            return status.STOPPED
        tree = worktree.prepare(self.repo, self.now)
        for name, command in fixes.setup(tree.path):
            if not self.step(name, command, tree).passed:
                return status.RED
        if left := worktree.changes(tree):  # the fix commit would carry them: a lockfile that is not frozen
            tickets.red(self.repo, steps.failed("setup-dirty", "git status --porcelain", left), self.now)
            return status.RED
        if self.repo.gate is None:
            lint = self.repo.commands.get("lint")
            ok = lint is None or self.step("lint", lint, tree).passed
            worktree.discard(tree)
            return status.READONLY if ok else status.RED
        return self._gate(tree, self.repo.gate)

    def _gate(self, tree: Tree, gate: str) -> str:
        for name, command in fixes.autofix(tree.path):
            if not self.step(name, command, tree).passed:
                worktree.discard(tree)
        if worktree.dirty(tree) and prep.ready(self.repo, lambda n, c, keep, lists: self.step(n, c, tree, keep, lists=lists)):
            self.step("commit", COMMIT, tree)
        if not self._gated(tree, gate) or self.red:
            worktree.discard(tree)
            return status.RED
        tickets.resolve(self.repo)
        coverage.run(self.repo, tree.path, self.now)  # after resolve: the gaps still open are counted again
        worktree.discard_changes(tree)  # reports the gate and coverage wrote are never pushed
        if not (self.push and worktree.ahead(tree)):
            return status.GREEN
        if not self.step("push", PUSH.format(base=tree.base), tree).passed:
            return status.RED
        deploy = deployline.declared(deployline.claude_md(tree.path))
        if deploy is None or deployline.is_none(deploy):
            return status.PUSHED
        return status.DEPLOYED if self._deployed(deploy, tree) else status.RED

    def _deployed(self, deploy: str, tree: Tree) -> bool:
        """Run the deploy: one step, or each command its `deploy-steps` lister prints, until one is not green."""
        lister = self.repo.commands.get(DEPLOY_STEPS)
        if lister is None:
            return self.step("deploy", deploy, tree).passed
        listed = self.step(DEPLOY_STEPS, lister, tree, MAX_GATE_STEPS)
        commands = [line.strip() for line in listed.tail.splitlines() if line.strip()]
        if listed.passed and not commands:
            tickets.red(self.repo, steps.failed(DEPLOY_STEPS, lister, "it printed no deploy commands"), self.now)
        return listed.passed and bool(commands) and all(self.step("deploy", c, tree).passed for c in commands)


def visit(repo: Repo, now: float, still: Callable[[], bool] = lambda: True, *, push: bool = True) -> str:
    """Visit one repo and return its result (`status.RESULTS`)."""
    return Visit(repo, now, still, push=push).run()
