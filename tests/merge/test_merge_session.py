"""A merge leaves a note alone while its repo card's run holds it: that run is not under the note's own id.

Live 2026-12-26: eef0d2c9-0 and 7cb56ab0-0 were merged into the umbrella 4ba3b481 while the sessions of the
repo cards e4248825-0 and 3307b291-0 worked on them, so a third session got both tasks again.
"""

import json

import pytest
from mergefakes import Rig
from test_merge_service import Brain, Clock, looked, make, seed
from todoimpl.board.state import RunState, run_dir, save
from todoimpl.errors.onefold import live_reason as ticket_reason
from todoimpl.http.backend import BackendError
from todoimpl.merge.live import merge_reason

CARD = "3307b291-0"
PART = {"title": "x", "human": False, "held": False}


def session(rig: Rig, stage: str, parts: list[str]) -> None:
    """Write the run of a repo card whose terminal session was given these parts."""
    extra = {"repotask": True, "term_parts": parts}
    save(run_dir(rig.root, CARD), RunState(task_id=CARD, stage=stage, extra=extra))


def test_a_note_in_a_repo_cards_session_is_not_merged(rig: Rig) -> None:
    seed(rig)
    service = make(rig, Brain(), Clock())
    shown = looked(service)["suggestions"][0]
    session(rig, "term", [shown["members"][1]["id"]])
    merge = looked(service)["suggestions"][0]["actions"][0]
    assert merge["enabled"] is False
    assert CARD in merge["reason"]
    with pytest.raises(BackendError) as err:
        service.merge(shown["id"])
    assert err.value.code == "disabled"
    assert rig.open_titles("kuhyx/a") == ["Make a text-free", "Make b text-free", "Other"]


def test_a_headless_run_holds_the_parts_of_its_last_drive(rig: Rig) -> None:
    ids = seed(rig)
    session(rig, "implement", [])
    (run_dir(rig.root, CARD) / "parts.json").write_text(json.dumps([PART | {"key": ids[0]}]))
    assert CARD in (merge_reason(rig.root, ids) or "")
    assert merge_reason(rig.root, ids[1:]) is None


@pytest.mark.parametrize("stage", ["shipped", "done_manually", "failed", "cancelled"])
def test_a_card_at_rest_holds_nothing(rig: Rig, stage: str) -> None:
    ids = seed(rig)
    session(rig, stage, ids)
    (run_dir(rig.root, CARD) / "parts.json").write_text(json.dumps([PART | {"key": ids[0]}]))
    assert merge_reason(rig.root, ids) is None


def test_other_notes_and_broken_neighbours_do_not_block(rig: Rig) -> None:
    ids = seed(rig)
    session(rig, "term", ["ffffffff-0"])
    broken = run_dir(rig.root, "eeeeeeee-0")
    broken.mkdir(parents=True)
    (broken / "state.json").write_text("{")
    assert merge_reason(rig.root, ids) is None


def test_ticket_folding_still_reads_only_a_notes_own_run(rig: Rig) -> None:
    ids = seed(rig)
    session(rig, "term", ids)
    assert ticket_reason(rig.root, ids) is None
