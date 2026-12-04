"""Items: a note's `## title` sections, done-marked in the body as `## [x] title` + `closed: ...`."""

from __future__ import annotations

import re
from dataclasses import dataclass

from todoimpl.repotask.model import Part
from todoimpl.todo_mcp.model import Task
from todoimpl.umbrella.note import is_umbrella

_HEADING = re.compile(r"^## (?!#)(\[x\] )?(.*)$")
_CHECK = re.compile(r"^done_check:\s*`?(.*?)`?\s*$", re.IGNORECASE)
_FENCE = "```"
# The labels of a Claude prompt (kuhy's what / where / must / done / verify, foss-audit's `## known`): a note
# whose every `## ` heading is one of them is one task, never one card per label (T2647).
PROMPT_LABELS = frozenset(
    {
        "what",
        "where",
        "why",
        "how",
        "must",
        "must not",
        "done",
        "verify",
        "known",
        "context",
        "constraints",
        "scope",
        "goal",
        "read first",
    }
)


@dataclass(frozen=True)
class Item:
    """One section of a note; `index` is its 0-based position among the note's sections."""

    note_id: str
    index: int
    title: str
    body: str
    repo: str | None
    status: str
    done_check: str | None
    created_by: str = "kuhy"
    note_check: str | None = None  # the note-level check this item ignores (multi-item note, no own check)
    parts: tuple[Part, ...] = ()  # set on a repo task's item (DOCS-repotask.md); empty on a section


@dataclass(frozen=True)
class Section:  # noqa: D101
    heading: int
    title: str
    done: bool
    lines: list[str]


def is_prompt(found: list[Section]) -> bool:
    """Say whether the sections are the labels of one prompt: two or more, every title a prompt label."""
    labels = [part.title.lower().rstrip(":").strip() for part in found]
    return len(labels) >= 2 and all(label in PROMPT_LABELS for label in labels)  # noqa: PLR2004


def sections(body: str) -> list[Section]:
    """Level-2 headings outside code fences; text before the first one belongs to no section.

    A prompt's labels (`is_prompt`) are no sections: the whole note is one part (T2647).
    """
    found = _headed(body)
    return [] if is_prompt(found) else found


def _headed(body: str) -> list[Section]:
    found: list[Section] = []
    fenced = False
    for number, line in enumerate(body.split("\n")):
        if line.lstrip().startswith(_FENCE):
            fenced = not fenced
        match = None if fenced else _HEADING.match(line)
        if match:
            found.append(Section(number, match.group(2).strip(), bool(match.group(1)), []))
        elif found:
            found[-1].lines.append(line)
    return found


def split_items(task: Task) -> list[Item]:
    """One Item per section; a note without sections is a single Item for the whole note."""
    parts = sections(task.body)
    # an umbrella's `## ` sections are its children, not items
    if not parts or is_umbrella(task.body):
        return [
            Item(task.id, 0, task.title, task.body, task.repo, task.status, task.done_check, task.created_by)
        ]
    items = []
    for index, part in enumerate(parts):
        lines = [line for line in part.lines if not (part.done and line.startswith("closed:"))]
        own = next((m.group(1) for line in lines if (m := _CHECK.match(line.strip()))), None)
        check = own or (task.done_check if len(parts) == 1 else None)
        ignored = task.done_check if check is None else None
        status = "done" if part.done else task.status
        text = "\n".join(lines).strip()
        item = Item(task.id, index, part.title, text, task.repo, status, check, task.created_by, ignored)
        items.append(item)
    return items


def mark_done(body: str, index: int, evidence: str) -> str:
    """Rewrite section `index`'s heading to `## [x] title` and add the `closed:` line."""
    lines = body.split("\n")
    part = sections(body)[index]
    lines[part.heading : part.heading + 1] = [f"## [x] {part.title}", f"closed: {' '.join(evidence.split())}"]
    return "\n".join(lines)
