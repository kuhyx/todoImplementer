"""T2665: a no-limit red or heavy build found fine and closed with no commit is not filed again."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

from todoimpl.errors import ledger, settle
from todoimpl.errors.record import AppError
from todoimpl.runner import appfix

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.todo_mcp.items import Item

RED = "d30-artillery-sim:nolimit-git"
CUT = "leetcode-guard:slow-nolimit-coverage"
HEAVY = "epopeja_karta:heavy-flutter-test"
APP = "kartka:02b0d43d9f"
SHIP = 1_796_466_000.0  # 2026-12-05, after the 12-01 red was seen


def _record(last_seen: float) -> AppError:
    seen = datetime.fromtimestamp(last_seen, UTC).isoformat(timespec="seconds")
    return AppError(
        app="d30-artillery-sim", repo="kuhyx/d30-artillery-sim", signature="nolimit-git", kind="nolimit.red",
        message="the no-limit runner found 'git fetch/worktree' red (git): make it green", count=1,
        first_seen=seen, last_seen=seen, build=0,
    )  # fmt: skip


def _ship(root: Path) -> dict[str, str]:
    for key in (RED, HEAVY, CUT, APP):
        ledger.put(root, key, state="ticket", repo="kuhyx/demo", title="t", count=1, starts=1)
    body = "\n".join(f"Error-Signature: {key}" for key in (RED, HEAVY, CUT, APP))
    appfix.shipped(root, root, cast("Item", SimpleNamespace(parts=(), body=body)), "", SHIP)
    return {key: entry["state"] for key, entry in ledger.load(root).items()}


def test_t2665_a_no_limit_red_or_heavy_build_shipped_with_no_commit_counts_as_shipped(tmp_path: Path) -> None:
    # the red found green, the build timed under 60 s; a cut step or an app error closed so is still not fixed
    assert _ship(tmp_path) == {RED: "shipped", HEAVY: "shipped", CUT: "ticket", APP: "ticket"}


def test_t2665_the_old_red_stays_closed_and_a_new_sighting_reopens_it(tmp_path: Path) -> None:
    _ship(tmp_path)
    settle.settle(tmp_path, {})  # the runner's report has no resolve hook
    entry = ledger.load(tmp_path)[RED]
    assert entry["state"] == "fixed"
    assert settle.reopens(entry, _record(SHIP - 4 * 86400)) is None  # the 12-01 sighting: not filed again
    assert settle.reopens(entry, _record(SHIP + 3600)) == 0  # red again on the runner's next visit: reopens
