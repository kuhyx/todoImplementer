"""T2582, T2641, T2647, T2687: every automatic error ticket runs on Sonnet 5.5 (Haiku from T2647 to T2687).

kuhy's parts and his own pick keep their model; since T2687 a public repo's free-model work (no-limit reds,
slow steps, heavy builds) runs on Sonnet too: nothing automatic goes on the free models.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from repofakes import IMPL, LIVE, PLAN, Rig
from todoimpl import modelpick
from todoimpl.board.state import RunState
from todoimpl.errors import ticket
from todoimpl.errors.record import AppError
from todoimpl.repotask import ticketmodel
from todoimpl.repotask.ids import repo_card_id
from todoimpl.runner import freeok
from todoimpl.todo_mcp.items import Item

if TYPE_CHECKING:
    from pathlib import Path

RECORD = AppError("demo", "kuhyx/demo", "07626036aa", "crash", "boom", 1, "2026-11-27T00:00:00+00:00",
                  "2026-11-27T00:00:00+00:00", 0)  # fmt: skip
TICKET = f"## {ticket.title(RECORD)}\n{ticket.body(RECORD)}"


PRIVATE = "kuhyx/hidden"


@pytest.fixture(autouse=True)
def _demo_public(monkeypatch: pytest.MonkeyPatch) -> None:
    """kuhyx/demo is public; every other repo counts as private (unknown is private too)."""
    monkeypatch.setattr(freeok, "public", lambda repo: repo == "kuhyx/demo")


def _model(rig: Rig) -> str:
    return str(next(a["value"] for a in rig.card("kuhyx/demo")["actions"] if a["id"] == "model"))


def test_t2647_an_app_ticket_card_runs_and_shows_haiku(rig: Rig) -> None:
    repo = rig.repo()
    rig.note(repo, "demo errors", TICKET)
    card = repo_card_id(repo)
    assert _model(rig) == ticketmodel.MODEL  # the picker presses Haiku before Start (T2647)
    rig.script(card, PLAN, IMPL, LIVE)
    rig.sched.start(card)
    rig.until(lambda: len(rig.world.calls()) >= 2)
    assert [c["model"] for c in rig.world.calls()[:2]] == [ticketmodel.MODEL] * 2
    rig.sched.cancel(card)


def test_t2582_a_card_with_a_kuhy_part_runs_the_default_model(rig: Rig) -> None:
    repo = rig.repo()
    rig.note(repo, "demo errors", TICKET + "\n\n## kuhy fix\nMake the kuhy fix.\ndone: it works")
    card = repo_card_id(repo)
    assert _model(rig) == modelpick.DEFAULT_MODEL
    rig.script(card, PLAN, IMPL, LIVE)
    rig.sched.start(card)
    rig.until(lambda: len(rig.world.calls()) >= 2)
    assert ticketmodel.MODEL not in [c["model"] for c in rig.world.calls()[:2]]
    rig.sched.cancel(card)


def test_t2582_the_mark_follows_the_parts_still_owed(tmp_path: Path) -> None:
    st = RunState(task_id="x-0", stage="implement", extra={ticketmodel.KEY: ticketmodel.MODEL})
    ticketmodel.mark(st, Item("abcd1234", 0, "kuhy", "Do it.", "kuhyx/demo", "todo", None), tmp_path)
    assert ticketmodel.of(st) is None
    st.extra[ticketmodel.KEY] = 3
    assert ticketmodel.of(st) is None


def _ticket(key: str, repo: str = "kuhyx/demo") -> Item:
    return Item("abcd1234", 0, f"Fix {key}", f"Error: x\nError-Signature: {key}", repo, "todo", None)


def test_t2687_a_private_repo_s_tickets_run_on_sonnet(tmp_path: Path) -> None:
    assert ticketmodel.for_item(_ticket("hidden:02b0d43d9f", PRIVATE), tmp_path) == ticketmodel.SONNET
    assert ticketmodel.for_item(_ticket("hidden:nolimit-0a1b2c3d4e", PRIVATE), tmp_path) == ticketmodel.SONNET


def test_t2687_a_public_repo_s_free_work_runs_on_sonnet_too(tmp_path: Path) -> None:
    assert (
        ticketmodel.for_item(_ticket("demo:02b0d43d9f"), tmp_path) == ticketmodel.MODEL == ticketmodel.SONNET
    )
    for key in ("demo:nolimit-0a1b2c3d4e", "demo:slow-gate-test-s3", "demo:heavy-flutter-build"):
        assert ticketmodel.for_item(_ticket(key), tmp_path) == ticketmodel.SONNET, key


def test_t2687_an_old_private_note_and_the_automatic_note_show_sonnet() -> None:
    body = "Umbrella: per-repo\nTier: haiku\nPrivate: all\n- [ ] kuhyx/hidden (aaaa1111)"
    assert ticketmodel.choose(None, (), body) == ticketmodel.SONNET
    auto = "Umbrella: per-repo\nTier: sonnet\nAutomatic: all\n- [ ] kuhyx/hidden (aaaa1111)"
    assert ticketmodel.choose(None, (), auto) == ticketmodel.SONNET
