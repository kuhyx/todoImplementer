"""A session whose turn ended while its shells still run: at work, or waiting for kuhy (`term/status.py`)."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import pytest

from test_term_status import DONE, NOTICE, NOW, PANE, REFUSED, _no, _reply, _session, _user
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
        ("**Two restarts are left, so please type your PIN twice more:**", True),
        ("For this task, nothing is left that I can do without his PIN.", True),
        ("The app now opens without your PIN.", False),
        ("There are no steps left for you.", False),
        ("**Steps left for you:** none.", False),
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


# ed136740-0 on 2026-12-28: its reply asked for his PIN, then a Stop hook got an answer that is not for him.
PIN = (
    "**DiagnosticsTool is off. It's now waiting for your PIN again.**\n\n"
    "**What's left:** Gboard. It needs a restart, so that's your PIN now and then once more."
)
TO_HOOK = (
    "The launcher errors aren't from this work.\n\nFor this task, nothing is left. The phone is still locked, "
    "and the job for the last five apps starts when he unlocks it."
)
ONE = "✻ Brewed for 11s · done 20:17\n❯ \n" + FOOT.format("1 shell")
DONE_YET = "Are we done now? (asked by a Stop hook, not by kuhy; answer it yourself, do not ask him.)"
WAITS = "Waiting detected (a hook, not kuhy). kuhy's rule: never wait on anything; either work or be finished."
REVISE = "Your reply gives kuhy manual steps. Before you stop: (1) Automate every step you can, and do it now"


def _fed(text: str) -> dict[str, Any]:
    """Return a Stop hook's word as Claude Code 2.1.358 writes it after a turn: a prompt nobody typed."""
    said = f'Stop hook blocking error from command "Stop": {text}'
    notice = "<task-notification>\n<summary>Stop hook feedback</summary>\n</task-notification>\n"
    rec = _user(f"{notice}<system-reminder>\n{said}\n</system-reminder>")
    return {**rec, "origin": {"kind": "task-notification"}}


def _inside(text: str) -> dict[str, Any]:
    """Return the same word inside the turn, as the hook's feedback was written before."""
    return _user(f"Stop hook feedback:\n{text}", meta=True)


@pytest.mark.parametrize(
    ("after", "kind", "word"),
    [
        ([DONE, _fed(DONE_YET), _reply(TO_HOOK)], "needs", "PIN"),  # his card
        ([_inside(DONE_YET), _reply(TO_HOOK)], "needs", "PIN"),
        ([DONE, _fed(DONE_YET), _reply("On it."), DONE, _fed(WAITS), _reply("It is his to do.")], "needs", "PIN"),
        ([DONE, _fed(DONE_YET), _reply("Type it now:\n1. Unlock the phone.\n2. Tap OK.")], "needs", "Tap OK"),
        # The hook told Claude to write the steps again, or answered for him: only the new reply counts.
        ([DONE, _fed(f"{DONE_YET}\n\n{REVISE}"), _reply("I typed it over adb.")], "working", ""),
        ([DONE, _fed("Yes, do it now."), _reply("It runs.")], "working", ""),
        ([DONE, _fed(DONE_YET), _reply("It went on. There's nothing you need to do.")], "working", ""),
        ([DONE, _user("I unlocked it"), _reply("Thanks, it goes on.")], "working", ""),  # he did it
        ([DONE, NOTICE, _reply("The phone is unlocked, it goes on.")], "working", ""),  # a task's end is news
    ],
)
def test_ed136740_an_answer_to_a_stop_hook_does_not_hide_what_he_was_asked(
    tmp_path: Path, after: list[dict[str, Any]], kind: str, word: str
) -> None:
    """kuhy, 2026-12-28: "shows as running and in progress but it is acutlaly waiting for me"."""
    run = _session(tmp_path, [_user("go"), _reply(PIN), *after, DONE], background=["shell"])
    view = status.read(run, alive=True, now=NOW, screen=lambda: ONE)
    assert view.kind == kind
    assert word in view.text


def test_a_refused_prompt_keeps_the_reply_before_it(tmp_path: Path) -> None:
    run = _session(tmp_path, [_user("go"), _reply(PIN), DONE, NOTICE, REFUSED], background=["shell"])
    assert status.read(run, alive=True, now=NOW, screen=lambda: ONE).kind == "needs"


RESULT = {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}}
PEER = {"type": "queue-operation", "operation": "enqueue", "content": '<cross-session-message from="uds:/x">hi'}
TYPED = {**PEER, "content": "I unlocked it"}
TAKEN = {"type": "attachment", "attachment": {"type": "queued_command", "origin": {"kind": "human"}}}
FROM_PEER = {"type": "attachment", "attachment": {"type": "queued_command", "origin": {"kind": "peer"}}}


def _call(age: float) -> dict[str, Any]:
    at = datetime.fromtimestamp(NOW - age, UTC).isoformat()
    return {"type": "assistant", "timestamp": at, "message": {"content": [{"type": "tool_use", "name": "Bash"}]}}


@pytest.mark.parametrize(
    ("records", "kind"),
    [
        ([_reply(PIN), DONE, _fed(DONE_YET), _reply("I'll follow the job."), _call(200)], "needs"),  # his card
        ([_reply(PIN), _call(200)], "needs"),
        ([_reply(PIN), _call(60)], "working"),  # a short command
        ([_reply("The build runs."), _call(900)], "working"),  # it asked him nothing
        ([_reply(PIN), DONE, _user("I unlocked it"), _call(900)], "working"),  # he did it
        ([_reply(PIN), _call(200), RESULT], "working"),  # Claude thinks
        ([_reply(PIN), _call(500), PEER], "needs"),  # another session wrote to it: the command still waits
        ([_reply(PIN), _call(500), TYPED], "working"),  # he wrote while the command ran
        ([_reply(PIN), _call(900), RESULT, TAKEN, _call(500)], "working"),  # and the turn took it in
        ([_reply(PIN), _call(900), RESULT, FROM_PEER, _call(500)], "needs"),
    ],
)
def test_ed136740_a_command_that_waits_for_him_is_no_work(
    tmp_path: Path, records: list[dict[str, Any]], kind: str
) -> None:
    """kuhy, 2026-12-28: "yes" to Needs you when Claude asked him and then sits on one command."""
    run = _session(tmp_path, [_user("go"), *records], age=5.0)  # queued messages keep the file fresh
    assert status.read(run, alive=True, now=NOW, screen=lambda: ONE).kind == kind


def test_an_agent_at_work_keeps_the_command_working(tmp_path: Path) -> None:
    run = _session(tmp_path, [_user("go"), _reply(PIN), _call(500)])
    (agents := tmp_path / "t" / "subagents").mkdir(parents=True)
    (agents / "a.jsonl").write_text("{}\n")
    os.utime(agents / "a.jsonl", (NOW - 20, NOW - 20))
    assert status.read(run, alive=True, now=NOW, screen=lambda: ONE).kind == "working"
