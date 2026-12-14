"""T2518: a stray-work part ticked with no commit ("none worth landing") closes and is never filed again."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

from todoimpl.errors import ledger
from todoimpl.runner import appfix, stray

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.todo_mcp.items import Item

KEY = f"demo:0123456789ab{stray.SUFFIX}"


def test_t2518_with_no_commit_only_stray_tickets_count_as_shipped(tmp_path: Path) -> None:
    other = (
        "kartka:02b0d43d9f"  # an app error closed with no code change is not fixed: the loop files it again
    )
    for key in (KEY, other):
        ledger.put(tmp_path, key, state="ticket", repo="kuhyx/demo", title="t", count=1, starts=1)
    item = cast("Item", SimpleNamespace(parts=(), body=f"Error-Signature: {KEY}\nError-Signature: {other}"))
    appfix.shipped(tmp_path, tmp_path, item, "", 5.0)
    states = {key: entry["state"] for key, entry in ledger.load(tmp_path).items()}
    assert states == {KEY: "shipped", other: "ticket"}
