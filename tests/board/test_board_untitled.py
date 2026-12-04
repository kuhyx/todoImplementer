"""An empty note (no title, no text) still makes a valid card: one blank title must not break /api/board."""

from board_helpers import Note, ctx
from contract_lib import validate
from todoimpl.board import board
from todoimpl.board.types import UNTITLED


def test_an_empty_note_gets_a_shown_title_and_the_board_keeps_its_contract() -> None:
    empty = Note(id="fa5869ae-0", title="", body="", repo=None, priority="medium", done_check=None)
    built = board.build_board([empty, Note()], {}, ctx(), "b")
    validate("board", built)
    assert [t["title"] for t in built["tasks"] if t["id"] == "fa5869ae-0"] == [UNTITLED]


def test_a_blank_title_is_untitled_too() -> None:
    built = board.build_board([Note(title="   ")], {}, ctx(), "b")
    validate("board", built)
    assert built["tasks"][0]["title"] == UNTITLED
