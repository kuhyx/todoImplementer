"""A card Start refuses for having no done line offers the input for it (kuhy, 2026-12-15, 56478566-0).

"I cant start this card because it has no 'Done' requirement but it does not allow me to enter it anywhere,
if the card is missing something it should show me the input for this something first."
"""

from __future__ import annotations

import pytest
from servicefakes import Rig
from todoimpl.board.precheck import NO_DONE
from todoimpl.http import bodies
from todoimpl.http.backend import BackendError


def _ids(card: dict[str, object]) -> dict[str, dict[str, object]]:
    return {a["id"]: a for a in card["actions"]}  # type: ignore[index, union-attr]


def test_a_repo_less_note_with_no_done_line_offers_done_when_and_saving_it_lets_start_go(rig: Rig) -> None:
    card = rig.note(title="https://www.ff.bio/ui/evangelion", body="https://www.materia-ui.com/", repo=None)
    offered = _ids(rig.card(card))
    assert offered["start"]["reason"] == NO_DONE
    assert offered["done-when"]["enabled"] is True
    rig.backend.done_when(card, text="  the board uses the materia look  ")
    note = next(iter(rig.fake.store.notes.values()))
    assert note.text.endswith("https://www.materia-ui.com/\n\nDone: the board uses the materia look")
    offered = _ids(rig.card(card))  # at once, no wait for the next fetch
    assert offered["start"]["reason"] != NO_DONE
    assert "done-when" not in offered


def test_a_repo_card_gets_the_line_in_its_first_open_part(rig: Rig) -> None:
    card = rig.note(body="## a\nfix a\n\n## b\nfix b")
    assert _ids(rig.card(card))["start"]["reason"] == NO_DONE
    rig.backend.done_when(card, text="both fixed")
    note = next(iter(rig.fake.store.notes.values()))
    assert "## a\nfix a\n\nDone: both fixed\n\n## b\nfix b" in note.text
    assert "done-when" not in _ids(rig.card(card))


def test_a_note_that_has_its_done_line_never_offers_the_input(rig: Rig) -> None:
    card = rig.note(body="fix a\n\nDone: a works", repo=None)
    assert "done-when" not in _ids(rig.card(card))


def test_an_unknown_card_is_not_found(rig: Rig) -> None:
    with pytest.raises(BackendError) as err:
        rig.backend.done_when("abcd1234-0", text="x")
    assert err.value.code == "not_found"


@pytest.mark.parametrize(
    ("body", "problem"),
    [
        ({"text": "it works"}, None),
        ({}, "body must be exactly {text}"),
        ({"text": "   "}, f"text must be 1..{bodies.MAX_DONE} characters"),
        ({"text": "x" * (bodies.MAX_DONE + 1)}, f"text must be 1..{bodies.MAX_DONE} characters"),
        ({"text": 3}, f"text must be 1..{bodies.MAX_DONE} characters"),
    ],
)
def test_the_body_is_one_non_blank_text(body: dict[str, object], problem: str | None) -> None:
    assert bodies.check("done-when", body) == problem
