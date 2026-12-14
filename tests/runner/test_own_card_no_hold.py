"""kuhy's own cards meet no board hold, only the plan limit (kuhy 2026-12-14, DOCS-tracking-allowance.md)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.repotask import files
from todoimpl.todo_mcp.items import Item

if TYPE_CHECKING:
    from pathlib import Path

NOW = 1_797_000_000.0
EARLY = NOW + 6.5 * 86400  # day 1 of the window: the allowance is 19 %


TICKET = "Fix the stall\nError-Signature: todoimplementer:stall-implement\n"


def test_a_card_with_no_mark_is_not_own(tmp_path: Path) -> None:
    (tmp_path / "c").mkdir()
    assert not files.own(tmp_path / "c")


MERGED = """Umbrella: per-repo
- [ ] kuhyx/book-guard (3ce0c76d)
- [ ] kuhyx/tutor (8d4480bf)
## kuhyx/book-guard (3ce0c76d)
book guard, 10k pages every year
## kuhyx/tutor (8d4480bf)
tutor, n minutes of learning every year
"""


def test_a_merge_of_kuhys_notes_is_own_though_claude_made_it() -> None:
    item = Item("7ea3770e", 0, "t", MERGED, None, "todo", None, "claude")
    assert files.is_own(item)
    assert not files.is_own(Item("aaaa0001", 0, "t", TICKET, None, "todo", None, "claude"))
