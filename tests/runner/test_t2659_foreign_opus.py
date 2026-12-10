"""T2659: a repo kuhy does not own runs on Opus 5.5, automatic tickets too (kuhy, 2026-12-05).

kuhy: "repos that are NOT MINE, should ALWAYS get opus 5.5 to fix them EVEN IF they are automatic tasks".
Live: `Sepci0/cleanup-plate`'s error tickets sat on the private one-note (Tier: haiku), run by Haiku.

T2687 (kuhy, 2026-12-08) puts every automatic ticket on one note on Sonnet, but kept this: "repos that I don't
own should still be in the same category but they should run on opus".
"""

from __future__ import annotations

import pytest
from todoimpl.board import state as store
from todoimpl.repotask import ticketmodel
from todoimpl.runner import chain, foreign, freeok, freeroute, haikurescue

FOREIGN = "Sepci0/cleanup-plate"
TICKET = "## Fix it\nError-Signature: cleanup-plate:heavy-uv-playwright\n"


@pytest.mark.parametrize(
    ("repo", "theirs"),
    [
        (FOREIGN, True),
        ("someone/x", True),
        ("kuhyx/kartka", False),
        ("Kuhyx/kartka", False),
        ("kartka", False),
        (None, False),
        ("", False),
    ],
)
def test_t2659_only_another_owner_is_foreign(repo: str | None, *, theirs: bool) -> None:
    assert foreign.foreign(repo) is theirs
    assert foreign.model(repo) == (foreign.OPUS if theirs else None)


def test_t2687_a_foreign_ticket_runs_on_opus_kuhys_repos_tickets_on_sonnet() -> None:
    assert ticketmodel.choose(FOREIGN, [], TICKET) == foreign.OPUS
    assert ticketmodel.choose("kuhyx/herosi", [], TICKET) == ticketmodel.SONNET
    assert ticketmodel.choose(FOREIGN, [], "## Fix the plate\nkuhy wrote this") == foreign.OPUS


@pytest.mark.parametrize("extra", [{}, {haikurescue.FAILS: 2, haikurescue.SONNET_KEY: 1}])
def test_t2659_opus_wins_over_the_haiku_rescue_and_the_sonnet_escalation(extra: dict[str, object]) -> None:
    st = store.RunState(task_id="umbr0005-3", stage="implement", repo=FOREIGN)
    st.extra.update(extra)
    item = type("Item", (), {"repo": FOREIGN, "parts": [], "body": TICKET})()
    ticketmodel.mark(st, item, None)  # type: ignore[arg-type]
    assert ticketmodel.of(st) == foreign.OPUS


def test_t2659_a_foreign_child_never_takes_the_free_route(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(freeok, "public", lambda repo: True)
    st = store.RunState(task_id="umbr0005-4", stage="implement", repo="other/public-app")
    st.extra[freeroute.FREE_FIRST] = True
    st.note_body = "## red\nError-Signature: public-app:nolimit-gate\n"
    assert chain.free_child(st) is False
    assert freeok.free_text("other/public-app", st.note_body) is False
