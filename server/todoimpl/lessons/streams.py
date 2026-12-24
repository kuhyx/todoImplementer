"""Which skills a run loaded: Skill tool_use events in its stream-json files."""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.usage.events import iter_events, per_file, restore, stream_files

if TYPE_CHECKING:
    from pathlib import Path


_MARK = b'"Skill"'  # a Skill tool_use's `"name": "Skill"`; json.dumps never escapes it


def skills_loaded(stream_path: Path) -> list[str]:
    """Ordered, de-duplicated `input.skill` of every Skill tool_use in one stream file.

    Kept with the usage page's facts, on disk too: a finished stream never changes, and one card's streams
    are up to 774 MB. Each restart read them again when the card was opened (17 % of the server's CPU).
    """
    try:
        return list(per_file("skills", stream_path, _parse))
    except OSError:
        return []


def _parse(stream_path: Path) -> list[str]:
    found: dict[str, None] = {}
    for event in iter_events(stream_path, _MARK):  # the other lines are never decoded
        message = event.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        for block in content if isinstance(content, list) else []:
            if not (
                isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") == "Skill"
            ):
                continue
            args = block.get("input")
            name = args.get("skill") if isinstance(args, dict) else None
            if isinstance(name, str) and name:
                found.setdefault(name)
    return list(found)


def run_skills(run_dir: Path) -> list[str]:
    """Skills loaded across all streams of a run (plan, implement, review, ...), first use first."""
    restore(run_dir.parent)
    merged: dict[str, None] = {}
    for stream in stream_files(run_dir):
        merged.update(dict.fromkeys(skills_loaded(stream)))
    return list(merged)
