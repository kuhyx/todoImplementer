"""A repo task end to end: one run over several parts, ticks, Ship closing only the ticked ones (T1912)."""

from __future__ import annotations

import pytest
from repofakes import Rig
from todoimpl.repotask.ids import repo_card_id
from todoimpl.runner.files import write_json
from todoimpl.runner.scheduler import RunnerError


def test_a_repo_with_only_human_work_cannot_be_started(rig: Rig) -> None:
    repo = rig.repo()
    rig.note(repo, "MANUAL WORK REQUIRED: rotate the key", "do it by hand")
    with pytest.raises(RunnerError, match="MANUAL WORK REQUIRED"):
        rig.sched.start(repo_card_id(repo))


def test_a_held_only_repo_has_nothing_for_the_run(rig: Rig) -> None:
    repo = rig.repo()
    rig.note(repo, "MANUAL WORK REQUIRED: rotate the key", "do it by hand")
    other = rig.note(repo, "held note", "## held\nx")
    write_json(rig.run_dir(f"{other}-0") / "state.json", {"x": 1})  # unreadable as a run: counts as in flight
    rig.cache.refresh()
    card = rig.card(repo)
    assert card["title"].startswith("MANUAL WORK REQUIRED")
    assert sorted(p["state"] for p in card["parts"]) == ["held", "human"]
    assert card["status"] == "yours"
