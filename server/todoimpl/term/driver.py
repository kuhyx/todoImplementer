"""Start or resume a card as a terminal session (DOCS-term.md).

The drive gives the card its worktree, writes the note as the first prompt and starts `ti-<card>`; then it
ends. The session works on in tmux; `term/watch.py` reads it from then on. `<root>/term.on` switches new
drives to this driver (the old stage pipeline runs while the file is absent). A card the pipeline ran goes
on in its own Claude session (`term/cutover.py`).
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING

from todoimpl import manyrepo, runoverride
from todoimpl.apikey.store import read_key
from todoimpl.atomic import write_text
from todoimpl.board import state as store
from todoimpl.board.status import TERM
from todoimpl.credits import route, sdk
from todoimpl.errors import close as errors_close
from todoimpl.newtask import images
from todoimpl.runner import manytrees, worktree

from . import appstore, capped, creditrepl, cutover, held, host, runon, step
from . import parts as term_parts

if TYPE_CHECKING:
    from collections.abc import Sequence

    from todoimpl.board.state import RunState
    from todoimpl.runner.pipeline import Ctx
    from todoimpl.todo_mcp.items import Item

STAGE = "term"
SWITCH = "term.on"
SYSTEM = "term-system.md"  # the board's lines for the session: --append-system-prompt, out of his transcript


def enabled(root: Path, card: str) -> bool:
    """Say whether a new drive of `card` starts a terminal session.

    An empty `<root>/term.on` switches every card; one that lists card ids (one per line) switches only those.
    """
    try:
        listed = (root / SWITCH).read_text(encoding="utf-8").split()
    except OSError:
        return False
    return not listed or card in listed


def prompt(item: Item) -> str:
    """Return the first prompt: the note as kuhy wrote it, its title and body, and nothing of the board's.

    kuhy (2026-12-20, 6b0ad1a0): "todo implementer seems to add this shit on every task, I did NOT add it". The
    run dir's whole attachment list (every older part's files) and the app store paragraph went after his text.
    Now his image links point at the local file (dufs needs a login), and the board's own lines go to `system`,
    so the line that names the repos of a task over several stays out (`manytrees.told` lists them there).
    """
    body, _ = images.localize(manyrepo.without(item.body), images.root())
    return "\n\n".join(p for p in (item.title.strip(), body) if p)


def system(
    item: Item, run_dir: Path, cwd: Path | None = None, trees: Sequence[manytrees.Tree] = ()
) -> str:
    """Return what the board tells the session besides the note, appended to its system prompt (not shown).

    A card that holds tickets gets the command that closes them (`errors/close.py`): the board no longer closes
    a finished ticket or marks its error shipped. A session whose `cwd` holds one of kuhy's Android apps is told
    how to put its build on his app store (`term/appstore.py`). A task over several repos gets the list of its
    `trees` (90e6bbdc-0). Each is told to name the step it is on, for its card (`term/step.py`, d169c86d-0).
    """
    parts = [manytrees.told(trees, run_dir.name)] if trees else []
    if errors_close.has_tickets([item.body, *(p.body for p in item.parts)]):
        parts.append(errors_close.hint(run_dir.name, run_dir.parent))
    if cwd is not None:
        parts.append(appstore.hint(cwd) or "")
    parts += [appstore.hint(tree.path) or "" for tree in trees if not tree.error]
    parts.append(step.TOLD)
    return "\n\n".join(p for p in parts if p)


def system_file(run_dir: Path) -> Path | None:
    """Return the card's `term-system.md` (what `system` wrote at the start), None when there is none."""
    path = run_dir / SYSTEM
    return path if path.is_file() else None


def _write_system(item: Item, run_dir: Path, cwd: Path, trees: Sequence[manytrees.Tree] = ()) -> None:
    text, path = system(item, run_dir, cwd, trees), run_dir / SYSTEM
    if text:
        write_text(path, text)
    else:
        path.unlink(missing_ok=True)


def cwd_of(st: RunState, run_dir: Path) -> Path:
    """Return where the session works: the card's worktree, else its run dir (a note with no repo)."""
    return Path(st.worktree) if st.worktree and Path(st.worktree).is_dir() else run_dir


class TermDriver:
    """One drive of a terminal card: start its session unless it runs, then rest at stage `term`."""

    def __init__(self, ctx: Ctx, state: RunState, item: Item) -> None:  # noqa: D107
        self.ctx, self.state, self.item = ctx, state, item

    def _trees(self) -> list[manytrees.Tree]:
        """Make the worktrees of a task over several repos, and note the repos on the run; [] for any other."""
        repos = () if self.item.repo else manyrepo.repos_of(self.item.body)
        if not repos:
            self.state.extra.pop(manytrees.KEY, None)
            return []
        trees = manytrees.make(repos, self.ctx.root, self.state.task_id, body=self.item.body)
        self.state.extra[manytrees.KEY] = list(repos)
        return trees

    def run(self) -> None:
        """Start `ti-<card>` in the card's worktree with the note (and notes sent before) as its prompt."""
        st, run_dir = self.state, self.ctx.run_dir
        card = st.task_id
        if not host.alive(card):
            st.extra.pop(TERM, None)  # what the session before said: "stuck" pinged his phone again (c7a42fa0-0)
        try:
            if self.item.repo and not st.worktree:
                worktree.attach(st, self.item.repo, self.ctx.root, body=self.item.body)
            if not host.alive(card):
                _write_system(self.item, run_dir, cwd_of(st, run_dir), self._trees())
            if not host.alive(card) and cutover.moves(st, STAGE):
                moving = "Moving to a terminal session: its headless turn ends first"
                self.ctx.publish({"type": "activity", "at": self.ctx.now(), "kind": "system", "text": moving,
                                  "tool": None})  # fmt: skip
                if not cutover.wait_old_turn(run_dir, self.ctx.cancelled):
                    st.stage, st.updated = "cancelled", self.ctx.now()
                    store.save(run_dir, st)
                    self.ctx.publish({"type": "stage", "stage": st.stage})
                    return
                resume(st, run_dir, str(st.session_id), cutover.text_of(st, self.ctx.inbox()))
                term_parts.give(st, run_dir, self.item)
            elif not host.alive(card):
                path, cwd = run_dir / host.PROMPT, cwd_of(st, run_dir)
                write_text(path, "\n\n".join([prompt(self.item), *self.ctx.inbox(), *held.texts(run_dir)]))
                host.start(card, cwd, run_dir, session_line(st, run_dir, prompt_file=path))
                held.clear(run_dir)  # sent while the session before this one handed off
                st.extra[term_parts.SEEN] = []  # a new session
                term_parts.give(st, run_dir, self.item)
                st.extra.pop(term_parts.MOVED, None)  # its prompt has the keys of now
        except Exception as exc:  # noqa: BLE001 - shown on the card; Retry starts it again
            st.stage, st.error = "failed", f"The terminal session could not start: {exc}"
            st.extra["failed_stage"] = STAGE
        else:
            st.stage, st.error, st.assignee = STAGE, None, "claude"
        st.updated = self.ctx.now()
        store.save(run_dir, st)
        self.ctx.publish({"type": "stage", "stage": st.stage})


def session_line(st: RunState, run_dir: Path, *, prompt_file: Path | None = None, resume: str | None = None,
                 text: str | None = None) -> str:  # fmt: skip
    """Return what the card's session runs: the credit REPL while the free credits have room, else `claude`.

    kuhy (2026-12-20): cards spent none of the free API credits while the daily allowance held the plan. The
    credits pay only for the Agent SDK, so a session on them is `term/creditrepl.py`, which hands itself to
    `claude --resume` on the plan at the cap. `st.extra["route"]` says which one the session started on.
    Its model and effort: kuhy's picks for the card, else his temporary default (`runoverride`), else no flag.
    """
    root, extra = run_dir.parent, system_file(run_dir)
    model, effort = runoverride.runs_on(st)
    python = sdk.python()
    if python is not None and read_key() is not None and route.choose(root, time.time()).route == route.CREDITS:
        st.extra["route"] = route.CREDITS
        runon.started(run_dir, model, effort, repl=True)
        return creditrepl.line(python=python, root=root, card=st.task_id, run_dir=run_dir,
                               prompt_file=prompt_file, resume=resume, text=text, pin=model,
                               effort=effort, system=extra)  # fmt: skip
    st.extra["route"] = route.PLAN
    runon.started(run_dir, model, effort)
    return host.claude_line(prompt_file, model=model, resume=resume, text=text, effort=effort, system=extra)


def resume(st: RunState, run_dir: Path, session_id: str, text: str | None) -> None:
    """Start an ended session again with `text` as its next prompt (`--resume`); None: idle.

    A session the context cap handed off refuses every prompt: a fresh one continues it from the handoff,
    `text` under the `Implement <handoff>` line (`capped.py`).
    """
    if (handoff := capped.handoff(session_id)) is not None:
        path = run_dir / host.PROMPT
        write_text(path, capped.prompt(handoff, text))
        host.start(st.task_id, cwd_of(st, run_dir), run_dir, session_line(st, run_dir, prompt_file=path))
        return
    host.start(st.task_id, cwd_of(st, run_dir), run_dir, session_line(st, run_dir, resume=session_id, text=text))
