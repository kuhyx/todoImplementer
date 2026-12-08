"""T2651: an automatic ticket names one goal, one proof command and one scope (kuhy, 2026-12-04).

Live (e5f5267e-0): every ticket said "Fix this error / bring this wait under 1 s". On red-gate tickets Haiku
fixed the error, then the live check left C1 unticked because the gate took 8-15 s (e5f5267e-5/-6/-8/-10/-22).
kuhy: "Implement all 5": a goal per kind, the exact verify command, a known-cause hint, a scope line, and a
Sonnet fallback (tests/umbrella/test_t2651_sonnet_rescue.py).
"""

from __future__ import annotations

import pytest

from errfakes import kartka_entry, rec
from loopfakes import World, old_tick
from todoimpl.errors import ticket
from todoimpl.errors.record import AppError, parse

GATE = "the no-limit runner found '.venv/bin/python -m pytest -q' red (gate): make it green"
NO_VENV = "exit 127 after 0 s: bash: line 1: .venv/bin/python: No such file or directory"
LIVE = f"""Fix wiki-kb: nolimit.red the no-limit runner found '.venv/bin/python -m pytest -q' red [nolimit-]

{ticket.OLD_GOAL}
{ticket.DONE}

Error: nolimit.red: {GATE}
Detail: {NO_VENV}
Seen: 4x, first 2026-11-28T02:19:50+00:00, last 2026-11-29T06:38:26+00:00
Error-Signature: wiki-kb:nolimit-gate"""


def record(**over: object) -> AppError:
    found = parse(rec(**over))
    assert found is not None
    return found


def test_t2651_an_error_ticket_has_no_one_second_goal() -> None:
    text = ticket.body(record())
    assert text.splitlines()[0] == ticket.GOAL
    assert "1 s" not in text
    assert ticket.SCOPE in text.splitlines()


def test_t2651_a_perf_ticket_keeps_the_wait_goal_and_its_how() -> None:
    lines = ticket.body(record(kind="perf.slow", message="the library took 2.4 s to show")).splitlines()
    assert lines[0] == ticket.WAIT_GOAL
    assert lines[2] == ticket.PERF
    assert ticket.SCOPE not in lines


def test_t2651_a_gate_step_ticket_takes_the_limit_its_message_names() -> None:
    heavy = "a build held a build slot for over 60 s (pre-commit run --all-files); make it finish under 60 s"
    lines = ticket.body(record(kind="perf.heavybuild", message=heavy)).splitlines()
    assert lines[0] == ticket.WAIT.format(limit=60)
    assert "1 s" not in lines[0]


def test_t2651_regoal_fixes_a_wait_goal_whose_limit_is_not_the_error_lines() -> None:
    heavy = "a build held a build slot for over 60 s (pre-commit run --all-files); make it finish under 60 s"
    goal = f"{ticket.WAIT_GOAL}\n{ticket.DONE}\n{ticket.PERF}"
    block = f"{goal}\n\nError: perf.heavybuild: {heavy}\nError-Signature: s:h"
    text = ticket.regoal(block)
    assert text is not None
    assert text.splitlines()[0] == ticket.WAIT.format(limit=60)
    assert ticket.regoal(text) is None
    app = block.replace(heavy, "the library took 2.4 s to show")
    assert ticket.regoal(app) is None  # an app wait keeps its 1 s
    kuhys = f"{ticket.WAIT_GOAL}\nmy own words about a wait"
    assert ticket.regoal(kuhys) is None


def test_t2651_a_red_gate_names_its_proof_command_and_the_fresh_clone_cause() -> None:
    lines = ticket.body(record(kind="nolimit.red", message=GATE, detail=NO_VENV, top_frame=None)).splitlines()
    assert lines[:2] == [ticket.GOAL, ticket.DONE]
    assert "Proof: in a fresh clone of the repo, `.venv/bin/python -m pytest -q` exits 0" in lines[2]
    assert lines[3] == ticket.FRESH_HINT
    assert lines[4] == ticket.SCOPE


def test_t2651_a_red_gate_with_another_failure_gets_no_fresh_clone_hint() -> None:
    text = ticket.body(record(kind="nolimit.red", message=GATE, detail="exit 1: 2 failed, 40 passed"))
    assert "Proof:" in text
    assert ticket.FRESH_HINT not in text


def test_t2651_regoal_rewrites_a_live_pre_t2651_ticket_once() -> None:
    text = ticket.regoal(LIVE)
    assert text is not None
    lines = text.splitlines()
    assert ticket.OLD_GOAL not in lines
    assert lines[2:7] == [ticket.GOAL, ticket.DONE, lines[4], ticket.FRESH_HINT, ticket.SCOPE]
    assert lines[4].startswith("Proof: in a fresh clone of the repo, `.venv/bin/python -m pytest -q`")
    assert lines[-1] == "Error-Signature: wiki-kb:nolimit-gate"
    assert ticket.regoal(text) is None  # nothing left to rewrite


def test_t2651_regoal_gives_a_perf_part_the_wait_goal_and_leaves_other_parts() -> None:
    perf = LIVE.replace("nolimit.red", "perf.slowstep").replace("wiki-kb:nolimit-gate", "kb:perf-x")
    note = f"## kuhy's part\nwrite the docs\n\n## ticket\n{perf}"
    text = ticket.regoal(note)
    assert text is not None
    assert text.startswith("## kuhy's part\nwrite the docs\n")
    assert ticket.WAIT_GOAL in text.splitlines()
    assert ticket.SCOPE not in text
    assert ticket.regoal("a note with no ticket") is None


def test_t2651_the_loop_rewrites_an_old_goal_line_when_it_sees_the_error_again(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A ticket filed before T2687 is a repo part (`old_tick`); its goal line still changes when seen again."""
    world.entries(kartka_entry(count=2))
    old_tick(world, monkeypatch)
    for note in world.fake.store.notes.values():  # as every ticket read before T2651
        note.text = note.text.replace(ticket.GOAL, ticket.OLD_GOAL)
    world.entries(kartka_entry(count=5))
    old_tick(world, monkeypatch)  # seen again: the count and the goal line change in one write
    (update,) = world.tools("update_task")
    assert ticket.OLD_GOAL not in update["body"]
    assert ticket.GOAL in update["body"]
    old_tick(world, monkeypatch)
    assert len(world.tools("update_task")) == 1
