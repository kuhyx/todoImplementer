"""The board's umbrella overlay reads each child's state once: the rows and the wait line share it."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from todoimpl.board import state as store
from todoimpl.board.status import WAITS_FOR
from todoimpl.board.umbrella import VIEW
from todoimpl.umbrella import view
from todoimpl.umbrella.store import RECORD, child_dir

if TYPE_CHECKING:
    from pathlib import Path

KIDS = [{"id": f"umbr0002-{n}", "title": "t", "repo": f"kuhyx/r{n}", "done": False} for n in (1, 2, 3)]


def test_each_child_state_is_read_once_per_overlay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for n in (1, 2):
        child = store.RunState(task_id=f"umbr0002-{n}", stage="checks", cost_usd=1.5)
        child.extra[WAITS_FOR] = {"lock": True, "who": f"card-{n}", "since": 10.0 * n}
        store.save(child_dir(tmp_path, f"umbr0002-{n}"), child)
    (child_dir(tmp_path, "umbr0002-3")).mkdir(parents=True)
    (child_dir(tmp_path, "umbr0002-3") / "state.json").write_text("{torn", encoding="utf-8")
    st = store.RunState(task_id="umbr0002-0", stage="implement", cost_usd=1.0)
    st.extra[RECORD] = {"kids": KIDS}
    reads: list[str] = []
    real = store.load
    monkeypatch.setattr(store, "load", lambda d: reads.append(str(d)) or real(d))
    shown = view.overlay(tmp_path, st, live=False, limit_until=None)
    assert sorted(reads) == sorted(str(child_dir(tmp_path, k["id"])) for k in KIDS)
    assert shown.extra[WAITS_FOR]["who"] == "card-1"
    assert shown.cost_usd == 4.0
    assert [r["stage"] for r in shown.extra[VIEW]["rows"]] == ["checks", "checks", "failed"]
    # the standalone helpers still read on their own, as the runner and tracking call them
    assert view.child_wait(tmp_path, st) == shown.extra[WAITS_FOR]
    assert view.rows(tmp_path, st, live=False, limit_until=None)[1] == 3.0
    torn = view.child_state(tmp_path, "umbr0002-3")
    assert torn is not None
    assert torn.stage == "failed"
