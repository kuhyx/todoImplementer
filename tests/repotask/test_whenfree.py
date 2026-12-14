"""Moved work starts on an event: a handoff onto a held repo card starts its next cycle once Ship is done."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from todoimpl.runner import whenfree
from todoimpl.runner.scheduler import RunnerError

if TYPE_CHECKING:
    from pathlib import Path


class Starter:
    """A Scheduler stand-in for `release`: its Start raises `error` (or records the card)."""

    def __init__(self, root: Path, error: RunnerError | None) -> None:
        self.root, self.error = root, error
        self.started: list[str] = []

    def start(self, card: str) -> None:
        if self.error is not None:
            raise self.error
        self.started.append(card)


@pytest.mark.parametrize(
    ("error", "kept"),
    [
        (
            RunnerError("no live note with id 475dc1d1", "not_found"),
            False,
        ),  # every part shipped: nothing to do
        (RunnerError("demo-0 is already running", "conflict"), False),  # kuhy started it meanwhile
        (RunnerError("todo MCP: connection refused", "not_found"), True),  # the todo app is away: retry later
    ],
    ids=["gone", "raced", "transient"],
)
def test_a_refused_release_keeps_the_flag_only_for_a_transient_failure(
    tmp_path: Path, error: RunnerError, kept: bool
) -> None:
    (tmp_path / "abcd1234-0").mkdir()
    whenfree.write(tmp_path / "abcd1234-0", 1.0)
    whenfree.release(Starter(tmp_path, error), "abcd1234-0")  # type: ignore[arg-type]
    assert whenfree.armed(tmp_path / "abcd1234-0") is kept


def test_recovery_skips_flags_whose_run_is_unreadable_or_not_shipped(tmp_path: Path) -> None:
    for card, state in (("aaaa0000-0", "{not json"), ("bbbb0000-0", None)):
        (tmp_path / card).mkdir()
        whenfree.write(tmp_path / card, 1.0)
        if state is not None:
            (tmp_path / card / "state.json").write_text(state, encoding="utf-8")
    sched = Starter(tmp_path, None)
    whenfree.recover(sched)  # type: ignore[arg-type]
    assert sched.started == []
