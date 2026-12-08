"""T2663: an app's slow wait (`perf.slow`) runs on Sonnet 5.5, not Haiku (kuhy, 2026-12-05).

kuhy: "perf.slow issues should be fixed with sonnet". Live: card 5ad97967-0 (leetcode-guard, part e8ae0d87-2,
`Error: perf.slow: slow wait: tk.mainloop`) would run on Haiku like every other automatic ticket (T2647).
Since T2687 every automatic ticket runs on Sonnet, a slow wait among them.
"""

from __future__ import annotations

import pytest

from todoimpl.board import state as store
from todoimpl.errors import ticket
from todoimpl.errors.record import AppError
from todoimpl.repotask import ticketmodel
from todoimpl.runner import foreign, freeok


def _ticket(kind: str, message: str, sig: str = "c890f31a21") -> str:
    record = AppError("leetcode-guard", "kuhyx/leetcode-guard", sig, kind, message, 9,
                      "2026-11-18T19:05:54Z", "2026-12-05T10:25:18Z", 0)  # fmt: skip
    return f"## {ticket.title(record)}\n{ticket.body(record)}"


SLOW = _ticket("perf.slow", "slow wait: tk.mainloop")
CRASH = _ticket("sync.failed", "RemoteSyncError: both backends failed", "9b6b9e3a09")


@pytest.mark.parametrize("public", [True, False])
def test_t2663_a_slow_wait_runs_on_sonnet_private_or_public(monkeypatch: pytest.MonkeyPatch, *, public: bool) -> None:
    monkeypatch.setattr(freeok, "public", lambda repo: public)
    assert ticketmodel.slow_wait(SLOW)
    assert ticketmodel.choose("kuhyx/leetcode-guard", [], SLOW) == ticketmodel.SONNET == "claude-sonnet-5-5"


def test_t2687_other_tickets_run_on_sonnet_too(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(freeok, "public", lambda repo: True)
    assert not ticketmodel.slow_wait(CRASH)
    assert ticketmodel.choose("kuhyx/diet-guard", [], CRASH) == ticketmodel.SONNET


@pytest.mark.parametrize("kind", ["perf.slowstep", "perf.heavybuild", "perf.stall"])
def test_t2663_only_perf_slow_itself_counts(kind: str) -> None:
    assert not ticketmodel.slow_wait(_ticket(kind, "make it finish under 60 s"))


def test_t2663_one_slow_wait_puts_the_run_on_sonnet(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(freeok, "public", lambda repo: True)
    assert ticketmodel.choose("kuhyx/leetcode-guard", [], f"{CRASH}\n\n{SLOW}") == ticketmodel.SONNET


def test_t2687_a_foreign_slow_wait_runs_on_sonnet_kuhys_own_task_there_on_opus() -> None:
    assert ticketmodel.choose("Sepci0/cleanup-plate", [], SLOW) == ticketmodel.SONNET
    assert ticketmodel.choose("Sepci0/cleanup-plate", [], "## Fix the plate\nkuhy's own words") == foreign.OPUS


def test_t2663_mark_records_sonnet(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(freeok, "public", lambda repo: True)
    st = store.RunState(task_id="5ad97967-0", stage="implement", repo="kuhyx/leetcode-guard")
    item = type("Item", (), {"repo": "kuhyx/leetcode-guard", "parts": [], "body": SLOW})()
    ticketmodel.mark(st, item, None)  # type: ignore[arg-type]
    assert ticketmodel.of(st) == ticketmodel.SONNET
