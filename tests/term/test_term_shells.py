"""A session whose turn ended while its shells still run: at work, or waiting for kuhy (`term/status.py`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from test_term_status import DONE, NOW, PANE, _no, _reply, _session, _user
from todoimpl.term import needs, status
from todoimpl.term.hooks import ti_status

if TYPE_CHECKING:
    from pathlib import Path


def test_2ed6252f_a_turn_that_waits_on_its_shells_is_working(tmp_path: Path) -> None:
    """kuhy, 2026-12-24: "another one shows waiting for me but nothing happens": 5 builds ran."""
    records = [_user("go"), _reply("I'll carry on as the builds arrive."), DONE]
    footer = PANE.replace("✻ Waiting for 8 background agents to finish", "✻ Baked for 16m 59s")
    for some in ("5 shells", "1 shell", "1 monitor"):
        pane = f"{footer}  ⏵⏵ bypass permissions on · {some} · ← 4 agents · ↓ to manage\n"
        (home := tmp_path / some).mkdir()
        run = _session(home, records)
        assert status.read(run, alive=True, now=NOW, screen=lambda pane=pane: pane).kind == "working"
        # A server it left on never wakes it: the card reaches him `SHELLS_WAIT` after its last word.
        late = NOW + status.SHELLS_WAIT
        assert status.read(run, alive=True, now=late, screen=lambda pane=pane: pane).kind == "finished"
    assert not status.background("● I closed 5 shells and 1 monitor.\n")


def test_6cf0c979_a_shell_that_waits_for_him_is_no_work(tmp_path: Path) -> None:
    """kuhy, 2026-12-24: "nothing is happening in this zession and yet it shows as in progress"."""
    reply = (
        "Not fully: testing `adb` on your real phone is still open. It needs the phone on your home Wi-Fi and "
        "your tap on **Allow**, so I can't do it from here. Everything else is finished."
    )
    pane = f"{PANE.replace('Waiting for 8 background agents to finish', 'Cooked for 25s')}  ⏵⏵ bypass · 1 shell · x\n"
    run = _session(tmp_path, [_user("go"), _reply(reply), DONE])
    view = status.read(run, alive=True, now=NOW, screen=lambda: pane)
    assert (view.kind, view.text) == ("needs", reply)
    # Agents still at work are work, whatever it asks him meanwhile.
    assert status.read(run, alive=True, now=NOW, screen=lambda: PANE).kind == "working"


def test_a_no_with_a_shell_left_on_waits_for_him(tmp_path: Path) -> None:
    pane = f"{PANE.replace('Waiting for 8 background agents to finish', 'Cooked for 25s')}  ⏵⏵ bypass · 1 shell · x\n"
    run = _session(tmp_path, _no(prompt=True))
    assert status.read(run, alive=True, now=NOW, screen=lambda: pane).kind == "needs"


@pytest.mark.parametrize(
    ("line", "his"),
    [
        ("**Your only step:** on home Wi-Fi, tap **Allow**.", True),
        ("Both need the phone on your home Wi-Fi and your tap on **Allow**.", True),
        ("The cap warning is still waiting on your answer.", True),
        ("The phone isn't connected, so I can't do that from here.", True),
        ("I need you to pick one, because nothing draws it, and I need your yes.", True),
        ("The CI run is remote, so I can't speed it up from here.", False),
        ("Nothing here needs you: the build goes on.", False),
        ("There's nothing left for you to do.", False),
        ("That doesn't need you.", False),
    ],
)
def test_what_hands_him_work(line: str, *, his: bool) -> None:
    assert bool(needs.lines(line)) is his


# The panes of two live sessions on 2.1.358 (2026-12-27): a shell and a reminder; an agent that is done.
FOOT = "  ⏵⏵ bypass permissions on · {} · ← 4 agents · ↓ to manage\n"
MIXED = "✻ Baked for 1m 16s · done 17:08 · 1 shell still running\n❯ \n" + FOOT.format("2 background tasks")
STALE = "✻ Waiting for 1 background agent to finish\n● The agent is done.\n✻ Baked for 28s · done 17:54\n❯ \n"
STEPS = "Tonight needs less from you than I said.\n\n**Your steps**\n1. **On the phone, log in.**\n2. **Join a call.**"
IDLE = "  ⏵⏵ bypass permissions on (shift+tab to cycle) · ← 4 agents\n"


@pytest.mark.parametrize(
    ("tasks", "pane", "reply", "age", "kind"),
    [
        (["shell", "timer"], MIXED, STEPS, 60.0, "needs"),  # his card
        (["shell", "timer"], MIXED, "I'll look again at 19:07.", 9000.0, "working"),  # the timer wakes it
        (["shell", "monitor"], MIXED, "The server is up.", 60.0, "working"),
        (["shell", "monitor"], MIXED, "The server is up.", 9000.0, "finished"),
        (["shell", "subagent"], MIXED, STEPS, 9000.0, "working"),
        (["subagent"], IDLE.replace("agents\n", "agents · ↓ to manage\n"), "Started.", 9000.0, "working"),
        (["subagent"], IDLE, "Started.", 60.0, "finished"),  # he stopped the agent: nothing wakes it
        ([], STALE + IDLE, "The agent is done.", 60.0, "finished"),
        ([], STALE + IDLE, STEPS, 60.0, "needs"),
    ],
)
def test_2ed6252f_what_runs_is_what_the_stop_hook_was_told(
    tmp_path: Path, tasks: list[str], pane: str, reply: str, age: float, kind: str
) -> None:
    """kuhy, 2026-12-27: "showed as in progress but in fact it stopped and needed me"."""
    run = _session(tmp_path, [_user("go"), _reply(reply), DONE], age=age, background=tasks)
    assert status.read(run, alive=True, now=NOW, screen=lambda: pane).kind == kind


def test_the_hook_keeps_what_a_stop_says_still_runs() -> None:
    stop = {
        "hook_event_name": "Stop",
        "background_tasks": [{"id": "b1", "type": "shell"}, {"id": "a1", "type": "subagent"}],
        "session_crons": [{"id": "c1", "schedule": "7 19 27 12 *"}],
    }
    data = ti_status.update({}, stop, NOW)
    assert data["background"] == ["shell", "subagent", status.TIMER]
    assert ti_status.update(data, {**stop, "background_tasks": [], "session_crons": []}, NOW)["background"] == []
    assert ti_status.update(data, {"hook_event_name": "Stop"}, NOW)["background"] is None  # an older claude
    assert "background" not in ti_status.update(data, {"hook_event_name": "SessionStart"}, NOW)
