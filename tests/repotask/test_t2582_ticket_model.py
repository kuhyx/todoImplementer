"""T2582, T2641, T2647, T2687: every automatic error ticket runs on Sonnet 5.5 (Haiku from T2647 to T2687).

kuhy's parts and his own pick keep their model; since T2687 a public repo's free-model work (no-limit reds,
slow steps, heavy builds) runs on Sonnet too: nothing automatic goes on the free models.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from todoimpl.board.state import RunState
from todoimpl.repotask import ticketmodel
from todoimpl.runner import freeok
from todoimpl.todo_mcp.items import Item

if TYPE_CHECKING:
    from pathlib import Path


PRIVATE = "kuhyx/hidden"


@pytest.fixture(autouse=True)
def _demo_public(monkeypatch: pytest.MonkeyPatch) -> None:
    """kuhyx/demo is public; every other repo counts as private (unknown is private too)."""
    monkeypatch.setattr(freeok, "public", lambda repo: repo == "kuhyx/demo")


def test_t2582_the_mark_follows_the_parts_still_owed(tmp_path: Path) -> None:
    st = RunState(task_id="x-0", stage="implement", extra={ticketmodel.KEY: ticketmodel.sonnet()})
    ticketmodel.mark(st, Item("abcd1234", 0, "kuhy", "Do it.", "kuhyx/demo", "todo", None), tmp_path)
    assert ticketmodel.of(st) is None
    st.extra[ticketmodel.KEY] = 3
    assert ticketmodel.of(st) is None


def _ticket(key: str, repo: str = "kuhyx/demo") -> Item:
    return Item("abcd1234", 0, f"Fix {key}", f"Error: x\nError-Signature: {key}", repo, "todo", None)


def test_t2687_a_private_repo_s_tickets_run_on_sonnet(tmp_path: Path) -> None:
    assert ticketmodel.for_item(_ticket("hidden:02b0d43d9f", PRIVATE), tmp_path) == ticketmodel.sonnet()
    assert ticketmodel.for_item(_ticket("hidden:nolimit-0a1b2c3d4e", PRIVATE), tmp_path) == ticketmodel.sonnet()


def test_t2687_a_public_repo_s_free_work_runs_on_sonnet_too(tmp_path: Path) -> None:
    assert (
        ticketmodel.for_item(_ticket("demo:02b0d43d9f"), tmp_path) == ticketmodel.sonnet() == ticketmodel.sonnet()
    )
    for key in ("demo:nolimit-0a1b2c3d4e", "demo:slow-gate-test-s3", "demo:heavy-flutter-build"):
        assert ticketmodel.for_item(_ticket(key), tmp_path) == ticketmodel.sonnet(), key


def test_t2687_an_old_private_note_and_the_automatic_note_show_sonnet() -> None:
    body = "Umbrella: per-repo\nTier: haiku\nPrivate: all\n- [ ] kuhyx/hidden (aaaa1111)"
    assert ticketmodel.choose(None, (), body) == ticketmodel.sonnet()
    auto = "Umbrella: per-repo\nTier: sonnet\nAutomatic: all\n- [ ] kuhyx/hidden (aaaa1111)"
    assert ticketmodel.choose(None, (), auto) == ticketmodel.sonnet()
