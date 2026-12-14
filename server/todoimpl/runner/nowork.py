"""A run the free models failed never goes free again (kuhy, 2026-12-07).

Card 3f9de200-0: the implement turn on the free models only read files, ticked its part and ended on `D:`.
The old stage pipeline then set `KEY` on the run; a run that carries it stays off the free route
(`chain._free`, `chain.free_child`). The pipeline is gone (DOCS-term.md, plan Step 3); old runs keep the mark.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from todoimpl.board.state import RunState


KEY: Final = "free_no_work"


def off_free(st: RunState | None) -> bool:
    """Say whether the free models failed this run: its turns never go free again."""
    return st is not None and bool(st.extra.get(KEY))
