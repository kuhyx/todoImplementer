"""The babysitter's brief: what is stuck, where to look, what to fix and how to land it (T2687)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.board import state as store
from todoimpl.board.parse import StateError
from todoimpl.umbrella import store as ustore

if TYPE_CHECKING:
    from pathlib import Path

VERDICT = "BABYSIT:"
NEEDS_KUHY = "needs kuhy"
CHILD_ERROR = 400  # characters of each child's error in the brief


def _recorded(run_dir: Path) -> set[str] | None:
    """Return the child ids the umbrella record still holds, None when the run has no record to ask.

    A child dropped as archived (60efce36-12, kuhyx/logo-review) keeps its failed run dir; the brief once
    sent the babysitter after it although the card no longer waited on it.
    """
    try:
        st = store.load(run_dir)
    except StateError:
        return None
    rec = st.extra.get(ustore.RECORD) if st is not None else None
    kids = rec.get("kids") if isinstance(rec, dict) else None
    return {k["id"] for k in kids if isinstance(k, dict) and "id" in k} if isinstance(kids, list) else None


def _children(run_dir: Path) -> list[str]:
    kids = run_dir / "children"
    if not kids.is_dir():
        return []
    held, lines = _recorded(run_dir), []
    for cdir in sorted(kids.iterdir()):
        if not cdir.is_dir():  # children/free-issues.jsonl sits beside the child dirs
            continue
        if held is not None and cdir.name not in held:  # dropped (archived): the card does not wait on it
            continue
        try:
            st = store.load(cdir)
        except StateError:
            continue
        if st is None or st.stage in ("shipped", "done_manually"):
            continue
        error = (st.error or "").replace("\n", " ")[:CHILD_ERROR]
        lines.append(f"- {cdir.name} {st.repo or '?'}: stage {st.stage}, tag {st.last_tag or '-'}. {error}")
    return lines


def brief(root: Path, card: str, title: str, why: str, repo_dir: Path) -> str:
    """Return the prompt of one babysitter session for `card`."""
    run_dir = store.run_dir(root, card)
    kids = _children(run_dir) or ["- (no child is open, or the run has no children)"]
    return "\n".join(
        [
            f"You are the board's babysitter (Opus) for card {card}: {title!r}.",
            "",
            "kuhy's rule (2026-12-08, T2687): automatic tasks and umbrella tasks must ALWAYS be either RUNNING or",
            "DONE. When they are not running and hit a problem, you FIX the release pipeline (the board itself,",
            "~/src/todoImplementer, or the environment it runs in) so they come back to running.",
            "",
            f"What is wrong now: {why}",
            f"Run dir: {run_dir} (state.json, events, issue log, children/<id>/state.json and their logs).",
            "Open children:",
            *kids,
            "",
            "Do this:",
            "1. Find the ROOT CAUSE for every stuck child: read the states, logs and the board code. Fix the",
            "   cause in the pipeline, not one child's symptom: the next ticket of that kind must not stick.",
            "   A repo checkout problem (no origin/main, not cloned, retired into kuhyx/archive) is pipeline work",
            "   too: make the board handle it (drop, clone, branch from the right base) instead of asking kuhy.",
            f"2. Work in this worktree of the board ({repo_dir}'s origin/main, detached). Follow its CLAUDE.md:",
            "   `make fast` green before a commit, plain commit message naming T2687 and the card.",
            "3. Land it: `git fetch origin && git rebase origin/main`, `git push origin HEAD:main` (never force),",
            f"   then deploy: `git -C {repo_dir} pull --ff-only && {repo_dir}/scripts/deploy.sh`.",
            "   Restarting the server is safe: turns and this session are units of their own.",
            "4. Do not press Retry or Start yourself: when you exit the board retries the card.",
            "5. Never edit kuhy's own notes or tasks; never touch another task's worktree.",
            "",
            f"End with exactly one line: `{VERDICT} fixed <what you changed>` or, only when nothing in software",
            f"can fix it (a phone that must be plugged in, a password only kuhy has), `{VERDICT} {NEEDS_KUHY}:",
            "<the one thing he must do>`.",
        ]
    )
