"""kuhy's Allow or Deny at the prompt one of his own sessions waits at (sessions/termsession.answer, DOCS-term-asking.md)."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from todoimpl.http import sessions as http_sessions
from todoimpl.sessions import termsession, where
from todoimpl.sessions.result import MutationResult
from todoimpl.term import asking, host

from test_term_asking import pane

if TYPE_CHECKING:
    import pytest

SID = "11111111-2222-4333-8444-555555555555"


def test_b6f1e5cb_allow_and_deny_press_the_keys_of_that_prompt_in_his_own_pane_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """kuhy, 2026-12-29, asked whether his own sessions get the buttons too: "yes"."""
    shows, pressed = {"s-11111111": pane("rm -rf /tmp/x")}, []

    def run(*args: str, **_: Any) -> Any:
        if args[0] == "copy-mode":  # each key first ends a scrolled-back view
            return SimpleNamespace(returncode=0, stderr="")
        assert args[:2] == ("send-keys", "-t")
        pressed.append(args[2:])
        shows["s-11111111"] = "● Removed"
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(host, "screen", lambda card: shows[card])
    monkeypatch.setattr(host, "alive", lambda card: card in shows)
    monkeypatch.setattr(host, "run", run)
    found: dict[str, termsession.Live] = {}
    monkeypatch.setattr(termsession, "lives", lambda: found)
    ask = asking.shown("s-11111111")
    assert ask is not None
    assert ask["command"] == "rm -rf /tmp/x"

    assert termsession.answer(SID, ask["id"], allow=True).summary == "Its claude is not running."
    found[SID] = termsession.Live("waiting", where.Place("Terminator"), 7)
    assert termsession.answer(SID, ask["id"], allow=True).summary == "It runs in Terminator on the PC: answer it there"
    found[SID] = termsession.Live("waiting", where.Place("tmux", "ti-d039860d-0"), 7)
    assert termsession.answer(SID, ask["id"], allow=True).refused  # a task card's pane
    found[SID] = termsession.Live("waiting", where.Place("tmux", "ti-s-11111111"), 7)
    late = termsession.answer(SID, "another", allow=True)
    assert (late.ok, late.refused, late.summary) == (False, True, asking.GONE)
    assert pressed == []

    assert termsession.answer(SID, ask["id"], allow=True).summary == "Allowed."
    assert termsession.answer(SID, ask["id"], allow=True).refused  # answered: a second tap presses nothing
    shows["s-11111111"] = pane("rm -rf /tmp/x")
    assert termsession.answer(SID, ask["id"], allow=False).summary == "Denied."
    assert pressed == [(host.pane("s-11111111"), "1"), (host.pane("s-11111111"), "2")]


def test_b6f1e5cb_the_answer_route_takes_exactly_its_body(monkeypatch: pytest.MonkeyPatch) -> None:
    did: list[tuple[str, str, bool]] = []

    def answer(sid: str, ask: str, *, allow: bool) -> MutationResult:
        did.append((sid, ask, allow))
        return MutationResult(ok=True, refused=False, summary="Allowed.", session=sid)

    monkeypatch.setattr(termsession, "answer", answer)
    found = http_sessions.POST_PATH.fullmatch("/api/sessions/answer")
    assert found is not None

    def post(body: object) -> int:
        return http_sessions.handle_post(None, found, json.dumps(body).encode()).status  # type: ignore[arg-type]

    good = {"id": SID, "ask": "a1", "allow": True}
    for bad in ({"id": SID, "ask": "a1"}, {**good, "allow": "yes"}, {**good, "allow": 1}, {**good, "ask": 1},
                {**good, "id": "x"}, {**good, "text": "hi"}, []):  # fmt: skip
        assert post(bad) == 400
    assert did == []
    assert post(good) == 200
    assert did == [(SID, "a1", True)]
