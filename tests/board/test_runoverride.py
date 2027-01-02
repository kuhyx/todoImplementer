"""kuhy's temporary default model and effort for every card, automatic ones too (4789e9db-0)."""

import json
import os
from pathlib import Path

import pytest
from board_helpers import Note, ctx, run
from contract_lib import validate
from todoimpl import effortpick, modelpick, runoverride
from todoimpl.board import board
from todoimpl.board.card import build_card
from todoimpl.board.state import RunState
from todoimpl.term import effort

FABLE, OPUS = modelpick.models()[0].id, "claude-opus-5-6"
OFF = runoverride.OFF


def _file(**values: object) -> None:
    Path(os.environ["TODOIMPL_SETTINGS"]).write_text(json.dumps(values), encoding="utf-8")


def _state(**extra: object) -> RunState:
    return RunState(task_id="c1", stage="term", started_at=0.0, extra=dict(extra))


def test_it_holds_until_its_end_and_keeps_the_other_settings() -> None:
    _file(credits_fallback=False)
    runoverride.save(FABLE, "max", 4, 1000.0)
    assert runoverride.read(1000.0 + 4 * 3600 - 1) == runoverride.Override(FABLE, "max", 1000.0 + 4 * 3600)
    assert runoverride.read(1000.0 + 4 * 3600) == OFF
    runoverride.save(FABLE, "default", None, 1000.0)
    assert runoverride.read(1e12) == runoverride.Override(FABLE, None, None)  # no end: until he turns it off
    runoverride.save("default", "default", 4, 1000.0)
    assert runoverride.read(1000.0) == OFF
    assert json.loads(Path(os.environ["TODOIMPL_SETTINGS"]).read_text()) == {"credits_fallback": False}


@pytest.mark.parametrize("saved", ["opus", [], {}, {"model": 3, "effort": "huge"}, {"model": OPUS, "until": "soon"}])
def test_a_broken_setting_is_off(saved: object) -> None:
    _file(run_override=saved)
    assert runoverride.read(0.0) == OFF


def test_a_cards_own_pick_wins_and_each_half_stands_alone() -> None:
    assert runoverride.runs_on(_state()) == (None, None)
    runoverride.save(OPUS, "low", None, 0.0)
    assert runoverride.runs_on(_state()) == (OPUS, "low")
    assert runoverride.runs_on(_state(**{modelpick.PIN: FABLE})) == (FABLE, "low")
    assert runoverride.runs_on(_state(**{effortpick.PIN: "max"})) == (OPUS, "max")
    runoverride.save("default", "low", None, 0.0)
    assert runoverride.runs_on(_state()) == (None, "low")


def test_the_card_pickers_press_it_until_the_card_has_its_own() -> None:
    on = ctx(usual=runoverride.Override(OPUS, "max"))

    def pressed(extra: dict[str, object] | None) -> list[object]:
        card = build_card(Note(), None if extra is None else run(stage="failed", extra=extra), on)
        validate("board", {**board.build_board([Note()], {}, on, "b"), "tasks": [card]})
        picks = [a for a in card["actions"] if a["id"] in ("model", "effort")]
        noted = [c["id"] for a in picks for c in a["choices"] if c.get("note") == "default"]
        assert noted == [OPUS, "max"]
        return [a["value"] for a in picks]

    assert pressed(None) == [OPUS, "max"]
    assert pressed({"last_model": "sonnet"}) == [OPUS, "max"]
    assert pressed({modelpick.PIN: FABLE, effortpick.PIN: "low"}) == [FABLE, "low"]


def test_the_sheet_is_told_what_usual_means() -> None:
    path = effort.settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        assert runoverride.view(0.0)["usual"] == {"effort": effortpick.FALLBACK}  # no settings: no model to name
        levels = {OPUS: {"effortLevel": "max"}}
        path.write_text(json.dumps({"model": "opus[1m]", "effortLevel": "low", "modelSettings": levels}))
        runoverride.save(FABLE, "high", None, 0.0)  # an override changes nothing about what usual is
        shown = runoverride.view(0.0)
        assert shown["usual"] == {"model": modelpick.label_of(OPUS), "effort": "max"}
        assert {m["id"]: m["effort"] for m in shown["models"]}[FABLE] == "low"
        validate("board", {**board.build_board([], {}, ctx(), "b"), "run_override": shown})
    finally:
        path.unlink(missing_ok=True)
