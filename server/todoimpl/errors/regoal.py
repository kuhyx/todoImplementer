"""Rewrite the pre-T2651 goal line of every open ticket: `python -m todoimpl.errors.regoal [--apply]`.

Until T2651 every automatic ticket said "Fix this error / bring this wait under 1 s": Haiku and the live
check took the 1 s half literally on red-gate tickets (e5f5267e-5/-6/-8/-10/-22 failed only on it). The loop
rewrites a ticket when it is seen again; this rewrites the open ones now, notes and the runs' own copies.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from todoimpl import atomic
from todoimpl.board import state as store
from todoimpl.board.parse import StateError
from todoimpl.board.state import run_root
from todoimpl.repotask.migrate import open_notes
from todoimpl.todo_mcp.client import TodoClient
from todoimpl.todo_mcp.model import TodoError

from .ticket import regoal

FILES = ("task.md", "plan.md")  # a child's own copies of its text: a Retry reads them, never rewrites them


def runs(root: Path, *, apply: bool) -> list[str]:
    """Rewrite the goal line in every failed run's `note_body`, task.md and plan.md; return their ids.

    Only a failed run: the server writes a live run's state itself, and a shipped one is history. Its
    sessions go, so its next turn reads the new text instead of resuming one that read the old.
    """
    done = []
    for path in sorted([*root.glob("*/state.json"), *root.glob("*/children/*/state.json")]):
        try:
            st = store.load(path.parent)
        except StateError:
            continue
        if st is None or st.stage != "failed":
            continue
        body = regoal(st.note_body or "")
        files = {
            name: text
            for name in FILES
            if (file := path.parent / name).is_file()
            and (text := regoal(file.read_text(encoding="utf-8"))) is not None
        }
        if body is None and not files:
            continue
        done.append(st.task_id)
        if not apply:
            continue
        for name, text in files.items():
            atomic.write_text(path.parent / name, text)
        if body is not None:
            st.note_body = body
        st.sessions.clear()  # a resumed session still holds the old goal from its first turn (e5f5267e-5)
        store.save(path.parent, st)
    return done


def main(argv: list[str] | None = None, client: TodoClient | None = None) -> int:
    """Print what changes; with `--apply` write it. Exit 1 when the todo app refuses something."""
    cli = argparse.ArgumentParser(prog="regoal", description="Rewrite pre-T2651 ticket goal lines.")
    cli.add_argument("--apply", action="store_true", help="write the change; without it nothing is changed")
    cli.add_argument("--root", type=Path, default=None, help="run root (default: the board's)")
    args = cli.parse_args(argv)
    try:
        todo = client or TodoClient.from_env()
        notes = [
            (note.id, text) for note in open_notes(todo) if (text := regoal(note.body or "")) is not None
        ]
        if args.apply:
            for note_id, text in notes:
                todo.update_task(note_id, body=text)
    except TodoError as exc:
        print(f"todo app: {exc}", file=sys.stderr)
        return 1
    ids = runs(args.root or run_root(), apply=args.apply)
    verb = "rewrote" if args.apply else "would rewrite"
    print(f"regoal: {verb} {len(notes)} note(s): {', '.join(n for n, _ in notes)}")
    print(f"regoal: {verb} {len(ids)} run(s): {', '.join(ids)}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
