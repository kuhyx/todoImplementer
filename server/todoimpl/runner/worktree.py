"""Per-task git worktrees in the task's repo: `kuhyx/<name>` lives at `~/src/<name>`."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from todoimpl.board import clone as clones
from todoimpl.board import retired
from todoimpl.board.repos import OWNER, is_clone_of, repo_path
from todoimpl.prompts.standing import REBASE_NOTE

from . import orphans, symindex
from .checks import clean_env
from .files import NeedsYouError, worktree_path

if TYPE_CHECKING:
    from todoimpl.board.state import RunState

# Machine-local files a repo's build needs but git ignores, by file name at any depth (T1860, T2687):
# tunedeck's chaquopy.buildPython lives in android/local.properties; a phone build of an app under
# app/android or daily-limits/app/android needs that dir's key.properties (release signing, phone_deploy
# exit 36 without it) and the Flutter app's lib/config/firebase_local.dart (no compile without it).
# A named list, not a glob: nothing else leaves the main clone.
MACHINE_LOCAL = frozenset({"local.properties", "key.properties", "firebase_local.dart"})
# The main clone's copy always wins: a session that wrote its own throwaway key (kartka, T2687) builds an
# APK that never installs over kuhy's, so a worktree copy that differs is replaced.
AUTHORITATIVE = frozenset({"key.properties"})
GIT_TIMEOUT = 50.0


class GitError(NeedsYouError):
    """A git command failed; the text carries its stderr tail."""


@dataclass(frozen=True)
class Worktree:
    """A task's worktree; `base_ref` is origin's default branch, `base_sha` the merge base with it."""

    path: Path
    branch: str
    base_sha: str
    base_ref: str
    remote_branch: str
    conflict: bool = False  # the rebase onto base_ref stopped on conflicts: left for the session to resolve


def git(
    cwd: Path, *args: str, check: bool = True, timeout: float | None = None
) -> subprocess.CompletedProcess[str]:
    """Run git with prompts off; a failure (when checked) or a timeout raises GitError."""
    timeout = GIT_TIMEOUT if timeout is None else timeout
    try:
        proc = subprocess.run(  # noqa: S603 - argv list, no shell
            ["git", *args],  # noqa: S607 - git from PATH (tests put a push-refusing shim first)
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            env=clean_env({"GIT_TERMINAL_PROMPT": "0"}),  # hooks run target repos' pre-commit (T1836)
        )
    except subprocess.TimeoutExpired as exc:
        msg = f"git {' '.join(args)} timed out after {timeout:g} s in {cwd}"
        raise GitError(msg, "run_failed") from exc
    if check and proc.returncode:
        msg = f"git {args[0]} failed in {cwd}: {output_tail(proc)}"
        raise GitError(msg, "run_failed")
    return proc


def output_tail(proc: subprocess.CompletedProcess[str], limit: int = 600) -> str:
    """Return the end of stdout then stderr of a finished command: findings print on either."""
    both = "\n".join(part for part in (proc.stdout.strip(), proc.stderr.strip()) if part)
    return both[-limit:]


def repo_dir(repo: str | None, *, clone: bool = False, public: bool = False) -> Path:
    """Return the local clone of a note's repo, or NeedsYouError saying what is missing.

    With `clone` (a run's first attach) a repo with no checkout anywhere is cloned to `<src>/<name>` with
    `gh repo clone`; a failed clone ends the run naming gh's error (T2079). A `kuhyx/<name>` repo GitHub does
    not have is a new project: it is created (`public` from the note's `visibility:` line) and cloned (T2377).
    """
    if not repo:
        msg = "The note has no repo: set kuhyx/<name> on it, or do it yourself"
        raise NeedsYouError(msg, "handed_to_you")
    owner, _, name = repo.rpartition("/")
    full = f"{owner or OWNER}/{name}"
    path = repo_path(full)  # the owner finds a clone in a differently named directory
    if not is_clone_of(path, repo) and clone:
        dest = clones.src_root() / name
        try:
            _clone_or_create(full, dest, public=public)
        except OSError as exc:
            msg = f"Repo {repo} has no local clone and cloning it into {dest} failed: {exc}"
            raise NeedsYouError(msg, "run_failed") from exc
        path = repo_path(full)
    if not is_clone_of(path, repo):
        msg = f"Repo {repo} is not cloned at {path}: clone it there, then start again"
        raise NeedsYouError(msg, "handed_to_you")
    return path


def _clone_or_create(full: str, dest: Path, *, public: bool) -> None:
    """Clone `full`; a kuhyx repo GitHub does not have is created first. Only gh NOT_FOUND creates.

    A repo kuhy retired into his archive repo, or merged into another repo and listed in
    `board/retired.py`'s local list, is never recreated: the note goes to kuhy instead.
    """
    try:
        clones.gh_clone(full, dest)
    except clones.RepoMissingError:
        if full.partition("/")[0].lower() != OWNER.lower() or dest.exists():  # another origin (T2272)
            raise
        name = full.partition("/")[2]
        if (why := retired.merged(full)) is not None:
            msg = f"Repo {why}, so it is not recreated: point the note at a live repo, or close it"
            raise NeedsYouError(msg, "handed_to_you") from None
        if (archive := clones.archived_in(OWNER, name)) is not None:
            msg = (
                f"Repo {full} was retired into {archive} ({name}/) and deleted on GitHub, so it is not"
                " recreated: point the note at a live repo, or close it"
            )
            raise NeedsYouError(msg, "handed_to_you") from None
        clones.gh_create(full, public=public)
        clones.gh_clone(full, dest)


def turn_dir(st: RunState) -> Path:
    """Return a turn's cwd: the run's worktree."""
    return Path(str(st.worktree))


def base_ref(repo: Path) -> tuple[str, str]:  # noqa: D103
    for branch in ("main", "master"):
        if (
            git(
                repo, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{branch}", check=False
            ).returncode
            == 0
        ):
            return f"origin/{branch}", branch
    msg = f"{repo} has no origin/main or origin/master to branch from"
    raise NeedsYouError(msg, "run_failed")


def _machine_local(repo: Path) -> list[str]:
    """Return the repo's ignored files named in MACHINE_LOCAL, relative paths, at any depth.

    `--directory` lists a wholly ignored dir (.venv, build, .claude/worktrees) as one entry, so the walk
    stays cheap and never picks a file out of another worktree or a build tree.
    """
    proc = git(
        repo, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory", check=False
    )
    return [rel for rel in proc.stdout.split("\0") if rel and Path(rel).name in MACHINE_LOCAL]


def copy_machine_local(repo: Path, wt: Path) -> None:
    """Copy the repo's ignored MACHINE_LOCAL files into the worktree where they are missing (T1860).

    Only files git ignores are copied, so `git add -A` can never ship them. A worktree's own copy stays,
    except an AUTHORITATIVE file that differs from the main clone's.
    """
    for rel in _machine_local(repo):
        src, dest = repo / rel, wt / rel
        if not src.is_file() or git(wt, "check-ignore", "-q", rel, check=False).returncode:
            continue
        if dest.exists() and (dest.name not in AUTHORITATIVE or dest.read_bytes() == src.read_bytes()):
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)


def has_conflicts(wt: Path) -> bool:
    """Return True while the worktree is mid-rebase or holds unmerged files (rebase or autostash conflict)."""
    rebasing = any(
        Path(wt, git(wt, "rev-parse", "--git-path", name).stdout.strip()).exists()  # absolute stays absolute
        for name in ("rebase-merge", "rebase-apply")
    )
    return rebasing or bool(git(wt, "diff", "--name-only", "--diff-filter=U", check=False).stdout.strip())


def _on(wt: Path, ancestor: str, descendant: str) -> bool:
    """Return True when `ancestor` is reachable from `descendant`."""
    return git(wt, "merge-base", "--is-ancestor", ancestor, descendant, check=False).returncode == 0


def on_origin(wt: Path, ref: str) -> bool:
    """Return True when HEAD is already on `ref`."""
    return git(wt, "merge-base", "--is-ancestor", "HEAD", ref, check=False).returncode == 0


def settled(wt: Path, ref: str) -> bool:
    """Return True when nothing is uncommitted and HEAD is on `ref`: what the run did is on origin (T2361)."""
    return not git(wt, "status", "--porcelain").stdout.strip() and on_origin(wt, ref)


def unresolved(wt: Path, ref: str) -> bool:
    """Return True while a rebase onto `ref` has not gone through: conflicts open, or `ref` not in HEAD."""
    return has_conflicts(wt) or not _on(wt, ref, "HEAD")


def _sync(wt: Path, ref: str, prev_base: str | None) -> tuple[str, bool]:
    """Rebase a reused worktree onto `ref` (autostash keeps loose edits); return (base sha, rebase stopped).

    Work the session already pushed (HEAD is on origin, past the old base) stays where it is with its old
    base, so the drawer diff keeps showing it. A conflict is left as git left it, never aborted (T1864).
    """
    head = git(wt, "rev-parse", "HEAD").stdout.strip()
    if prev_base and head != prev_base and _on(wt, head, ref):
        return prev_base, False
    failed = False
    if not has_conflicts(wt):  # else an earlier conflict nobody resolved yet: leave it alone
        failed = git(wt, "rebase", "--autostash", ref, check=False).returncode != 0
    stopped = failed or has_conflicts(wt)  # a refused rebase, a stop, or an autostash that conflicts (exit 0)
    return git(wt, "merge-base", "HEAD", ref).stdout.strip(), stopped


def holders(repo: Path, branch: str) -> list[Path]:
    """Return every worktree of `repo` that has `branch` checked out."""
    out, path = [], None
    for line in git(repo, "worktree", "list", "--porcelain", check=False).stdout.splitlines():
        if line.startswith("worktree "):
            path = Path(line.removeprefix("worktree "))
        elif line == f"branch refs/heads/{branch}" and path is not None:
            out.append(path)
    return out


def free_branch(repo: Path, branch: str, path: Path) -> bool:
    """Free the run's own branch from a stray worktree elsewhere; False when one must stay (kuhy, 2026-12-12).

    `todo/<run id>` belongs to this run alone, so another worktree holding it is a stray: a sandbox's copy
    (a live check's board under a fake HOME) or an older run dir. A clean stray is removed: its commits stay
    on the branch. A stray with uncommitted edits is left as it is and the caller adds with `--force`.
    """
    kept = False
    for other in holders(repo, branch):
        if other == path or not other.is_dir():  # a gone dir: `worktree prune` already dropped it
            continue
        dirty = git(other, "status", "--porcelain", check=False)
        if dirty.returncode or dirty.stdout.strip():
            kept = True
        elif git(repo, "worktree", "remove", str(other), check=False).returncode:
            kept = True
    return not kept


def add(
    repo: Path,
    root: Path,
    run_id: str,
    prev_base: str | None = None,
    *,
    sync: bool = True,
    path: Path | None = None,
) -> Worktree:
    """Create the run's worktree on branch `todo/<item id>` from origin's default branch, or reuse it rebased.

    A reused worktree is rebased onto origin's default branch (T1864): a card whose worktree predates work
    that already landed must not start from the old tree. `prev_base` is the base the run recorded; with
    `sync` off the reused tree is left as it is. `path` is where a card with many trees wants this one
    (`manytrees.py`).
    """
    git(repo, "fetch", "--quiet", "origin", check=False)
    ref, remote_branch = base_ref(repo)
    path = path or worktree_path(root, run_id)
    branch = f"todo/{run_id}"
    reused = (path / ".git").exists()
    if not reused:
        path.parent.mkdir(parents=True, exist_ok=True)
        git(repo, "worktree", "prune")
        exists = (
            git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", check=False).returncode == 0
        )
        force = ["--force"] if exists and not free_branch(repo, branch, path) else []
        git(repo, "worktree", "add", *force, *([str(path), branch] if exists else ["-b", branch, str(path), ref]))
    copy_machine_local(repo, path)
    symindex.start(path)  # ctags index for `sym`, in the background
    if reused and sync:
        base, stopped = _sync(path, ref, prev_base)
    else:
        keep = prev_base if reused else None  # an untouched reused tree keeps the base the run recorded
        base, stopped = keep or git(path, "merge-base", "HEAD", ref).stdout.strip(), False
    return Worktree(path, branch, base, ref, remote_branch, stopped and unresolved(path, ref))


def attach(st: RunState, repo_name: str | None, root: Path, *, body: str = "") -> None:
    """Point the run at its worktree (create or rebase it) and record base, branch and any conflict.

    No rebase while a turn of the old server is still editing the worktree (it is adopted after this), nor
    in the Ship drive: ship rebases itself and must never commit a half-rebased tree. `body` is the item's
    text: its `visibility:` line picks how a missing kuhyx repo is created (T2377).
    """
    quiet = st.stage == "shipping" or orphans.read(root / st.task_id) is not None
    wt = add(
        repo_dir(repo_name, clone=True, public=clones.wants_public(body)),  # T2377
        root,
        st.task_id,
        st.base_sha if st.worktree else None,
        sync=not quiet,
    )
    st.worktree, st.branch, st.base_sha = str(wt.path), wt.branch, wt.base_sha
    st.extra["base_branch"] = wt.remote_branch
    if wt.conflict:
        st.extra["rebase_conflict"] = wt.base_ref
    elif not quiet:
        st.extra.pop("rebase_conflict", None)


def conflict_notes(st: RunState) -> tuple[str, ...]:
    """Return the prompt note for a rebase conflict, for as long as the session has not resolved it."""
    ref = st.extra.get("rebase_conflict")
    if ref and st.worktree and unresolved(Path(st.worktree), str(ref)):
        return (REBASE_NOTE.format(ref=ref),)
    return ()


def remove(repo: Path, wt: Path, branch: str) -> None:  # noqa: D103
    git(repo, "worktree", "remove", "--force", str(wt), check=False)
    git(repo, "branch", "-D", branch, check=False)
