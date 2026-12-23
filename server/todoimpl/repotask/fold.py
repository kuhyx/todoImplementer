"""What folding one repo note into another does to the text (DOCS-repotask-migrate.md). Pure: no todo call.

The open sections of the source go to the end of the target, so no section of the target gets a new index. A
section that moves gets a new part key (`<note id8>-<section index>`); `Folded.moved` says which.
"""

from __future__ import annotations

from dataclasses import dataclass

from todoimpl import notesize
from todoimpl.todo_mcp.compact import compact
from todoimpl.todo_mcp.items import sections
from todoimpl.todo_mcp.model import Task, TodoError

PRIORITIES = ("low", "medium", "high")
CHECK = "done_check:"
_FENCE = "```"


@dataclass(frozen=True)
class Folded:
    """The target as it is after the fold; `moved` maps the source's open part keys to their new ones."""

    title: str
    body: str
    priority: str
    status: str
    moved: dict[str, str]
    added: int

    @property
    def fits(self) -> bool:
        """Say whether the note stays within kuhy's 15 KB."""
        return notesize.fits(f"{self.title}\n\n{self.body}")


def flat(text: str) -> str:
    """Return the text as two copies of a section are compared: whitespace differences do not count."""
    return " ".join(text.split())


def shared_title(repo: str) -> str:
    """Return the title the todo app gives a repo's one note (its `repoNoteTitle`)."""
    return f"{repo.rpartition('/')[2]} todos"


def top(one: str, other: str) -> str:
    """Return the higher of two priorities."""
    return max((one, other), key=lambda p: PRIORITIES.index(p) if p in PRIORITIES else 1)


def _own_title(note: Task) -> str:
    """Return what the note's title says beyond `<name> todos`: empty for the shared title itself."""
    shared = shared_title(note.repo or "")
    return "" if note.title.strip() == shared else note.title.removeprefix(f"{shared}: ").strip()


def _has_check(lines: list[str]) -> bool:
    return any(line.strip().lower().startswith(CHECK) for line in lines)


def _block(title: str, lines: list[str], check: str | None) -> str:
    """One `## ` section; the note-level done_check becomes a line inside it when the section has none."""
    body = list(lines)
    if check and not _has_check(body):
        body.insert(0, f"{CHECK} {check}")
    return "\n".join([f"## {title}", *body]).rstrip()


def _whole(note: Task) -> str:
    """Return a note without sections as one section.

    Its text may still hold `## ` lines: the labels of one prompt (`## what`, `## where`). They go one level
    down, else each label would become a part of its own once other sections stand beside it.
    """
    lines, fenced = [], False
    for line in note.body.split("\n"):
        if line.lstrip().startswith(_FENCE):
            fenced = not fenced
        lines.append(f"#{line}" if line.startswith("## ") and not fenced else line)
    return _block(_own_title(note) or note.title, lines, note.done_check)


def blocks(note: Task) -> list[tuple[str | None, str]]:
    """Return the note's open sections as (part key, text).

    A note without sections is one; text before the first section is one too, with no key (no part shows it).
    """
    found = sections(note.body)
    if not found:
        return [(f"{note.id[:8]}-0", _whole(note))]
    preamble = "\n".join(note.body.split("\n")[: found[0].heading]).strip()
    check = note.done_check if len(found) == 1 else None
    out: list[tuple[str | None, str]] = []
    if preamble:
        out.append((None, _block(_own_title(note) or note.title, preamble.split("\n"), None)))
    return out + [
        (f"{note.id[:8]}-{i}", _block(s.title, s.lines, check)) for i, s in enumerate(found) if not s.done
    ]


def target_body(note: Task) -> str:
    """Return the target's body as the fold starts from it: a note without sections becomes section 0."""
    found = sections(note.body)
    if not found:
        return _whole(note)
    lines = note.body.split("\n")
    if len(found) == 1 and note.done_check and not _has_check(found[0].lines):
        lines.insert(found[0].heading + 1, f"{CHECK} {note.done_check}")
    own = _own_title(note)
    if own and own not in {s.title for s in found} and own != lines[0].strip():
        lines[:0] = [own, ""]  # the note is renamed: what kuhy called it stays, above the first section
    return compact("\n".join(lines))


def open_sections(body: str) -> dict[int, str]:
    """Return the open sections of a body as index -> text to compare (`flat`)."""
    return {i: flat(_block(s.title, s.lines, None)) for i, s in enumerate(sections(body)) if not s.done}


def fold(target: Task, source: Task) -> Folded:
    """Return the target with the source's open sections; a section it already holds is not added twice."""
    base = target_body(target).rstrip()
    have = {text: i for i, text in open_sections(base).items()}
    count = len(sections(base))
    moving: list[str] = []
    moved: dict[str, str] = {}
    for key, text in blocks(source):
        at = have.setdefault(flat(text), count + len(moving))
        if at == count + len(moving):
            moving.append(text)
        if key is not None:
            moved[key] = f"{target.id[:8]}-{at}"
    body = "\n\n".join([base, *moving])
    now = open_sections(body)
    if len(sections(body)) != count + len(moving) or any(now.get(i) != text for text, i in have.items()):
        msg = f"the sections of {source.id[:8]} would not stay sections in {target.id[:8]} (an open ``` block?)"
        raise TodoError(msg)
    status = "in progress" if "in progress" in {target.status, source.status} else target.status
    title = shared_title(target.repo or "")
    return Folded(title, body, top(target.priority, source.priority), status, moved, len(moving))
