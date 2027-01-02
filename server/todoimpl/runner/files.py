"""Run-dir layout (streams beside state.json, as todoimpl.usage globs them) and atomic JSON helpers."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from todoimpl import atomic, fastjson

if TYPE_CHECKING:
    from pathlib import Path

STREAM_SUFFIX = ".stream.jsonl"
EXIT_SUFFIX = ".exit.json"  # written by the turn host when claude exits: the turn is over
INBOX = "inbox.json"  # Send-to-Claude notes waiting for the run's next turn
ROUTE_SUFFIX = ".route"  # `plan` or `credits`: which route started the turn (read again after a restart)


class NeedsYouError(Exception):
    """The run cannot go on without kuhy; `text` names exactly what is needed, `kind` is a needs_kind."""

    def __init__(self, text: str, kind: str = "run_failed", stage: str | None = None) -> None:  # noqa: D107
        super().__init__(text)
        self.kind = kind
        self.text = text
        self.stage = stage  # the stage a Retry restarts, when it is not the one that raised


def write_json(path: Path, data: object, *, durable: bool = True) -> None:  # noqa: D103
    atomic.write_text(path, json.dumps(data, indent=2, sort_keys=True) + "\n", durable=durable)


def read_json(path: Path | str) -> Any:  # noqa: ANN401, D103
    try:
        return fastjson.loads(fastjson.read_bytes(path))
    except OSError, ValueError:
        return None


CHILDREN_DIR = "children"  # an umbrella's child run dirs: <root>/<umbrella card>/children/<child id>/


def root_of(run_dir: Path) -> Path:
    """Return the run root a run dir belongs to (one level up; an umbrella child is two levels deeper)."""
    parent = run_dir.parent
    return parent.parent.parent if parent.name == CHILDREN_DIR else parent


def worktree_path(root: Path, run_id: str) -> Path:
    """Decide the worktree location in one place: `<root>/<item id>/wt`."""
    return root / run_id / "wt"


def sibling(run_dir: Path, stem: str, suffix: str) -> Path:
    """Return `<run_dir>/<stem><suffix>`: the stem names every file of one turn."""
    return run_dir / f"{stem}{suffix}"
