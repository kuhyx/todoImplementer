"""The Driver of a card: since the cutover (plan Step 3) every card is a terminal session (DOCS-term.md)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.term import driver as term_driver

if TYPE_CHECKING:
    from todoimpl.board.state import RunState
    from todoimpl.runner.pipeline import Ctx
    from todoimpl.todo_mcp.items import Item


def driver_for(ctx: Ctx, state: RunState, item: Item) -> term_driver.TermDriver:
    """Return the Driver of a card: its terminal session, started or resumed (`term/cutover.py`)."""
    return term_driver.TermDriver(ctx, state, item)
