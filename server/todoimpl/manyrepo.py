"""One task over several repos: a note with no `repo` whose header names them (DOCS-repotask-newtask.md).

    # <title>
    Repos: kuhyx/a, kuhyx/b
    <kuhy's text>

kuhy, 2027-01-01 (90e6bbdc-0): "when i pick multiple specific repos in todoimplementer to be done, i don't want
the todo implementer to create n separate tasks i want it to create one task that will know that it has to
probably work and check those n repos". The note is one card with one session, which gets a worktree of each repo
(`runner/manytrees.py`).

Pure text functions; nothing here imports another todoimpl module.
"""

from __future__ import annotations

import functools
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

_REPO = r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"
_LINE = re.compile(rf"^Repos:\s*({_REPO}(?:\s*,\s*{_REPO})+)\s*$")
_FENCE = "```"


def _find(lines: list[str]) -> tuple[int, tuple[str, ...]] | None:
    """Return the line that names the repos, and them: before the first `## ` heading, outside code fences."""
    fenced = False
    for number, line in enumerate(lines):
        if line.lstrip().startswith(_FENCE):
            fenced = not fenced
        if fenced:
            continue
        if line.startswith("## "):
            return None
        if found := _LINE.match(line.strip()):
            return number, tuple(dict.fromkeys(re.split(r"\s*,\s*", found.group(1))))
    return None


@functools.lru_cache(maxsize=4096)  # pure in the text; the board asks it for each repo-less note
def repos_of(body: str) -> tuple[str, ...]:
    """Return the repos the note's header names, () for any other note."""
    found = _find((body or "").split("\n"))
    return () if found is None else found[1]


def with_repos(text: str, repos: Sequence[str]) -> str:
    """Return the note's body: the line with the repos, then the text.

    A `## ` heading of the text goes one level down: it would split the note into a card per heading.
    """
    out, fenced = [], False
    for line in text.split("\n"):
        if line.lstrip().startswith(_FENCE):
            fenced = not fenced
        out.append(f"#{line}" if line.startswith("## ") and not fenced else line)
    return "\n\n".join(p for p in (f"Repos: {', '.join(repos)}", "\n".join(out).strip()) if p)


def without(body: str) -> str:
    """Return the body less the line with the repos."""
    lines = body.split("\n")
    found = _find(lines)
    if found is not None:
        del lines[found[0]]
    return "\n".join(lines).strip()
