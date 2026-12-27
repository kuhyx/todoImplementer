"""A card's terminal session read from its transcript and term.json (DOCS-term.md)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from todoimpl.term import driver, host, lastturn, needs, status

HOOK = str(Path(status.__file__).parent / "hooks" / "ti_status.py")
NOW = 1_797_000_000.0


def _user(text: str, *, meta: bool = False) -> dict[str, Any]:
    return {"type": "user", "isMeta": meta, "message": {"role": "user", "content": text}}


def _reply(text: str, **extra: Any) -> dict[str, Any]:
    return {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}, **extra}


DONE = {"type": "system", "subtype": "turn_duration"}
BLOCKED = {"type": "system", "subtype": "stop_hook_summary", "hookErrors": ["Are we done now?"]}


def _session(tmp_path: Path, records: list[dict[str, Any]], *, age: float = 60.0, **term: Any) -> Path:
    run = tmp_path / "run"
    run.mkdir()
    path = tmp_path / "t.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    os.utime(path, (NOW - age, NOW - age))
    (run / status.FILE).write_text(json.dumps({"session_id": "s1", "transcript": str(path), **term}))
    return run


def test_a_prompt_with_no_turn_end_is_working(tmp_path: Path) -> None:
    run = _session(tmp_path, [_user("do it"), _reply("on it")])
    assert status.read(run, alive=True, now=NOW).kind == "working"


def test_a_stop_hook_continuation_stays_working(tmp_path: Path) -> None:
    records = [
        _user("do it"),
        _reply("done"),
        _user("Stop hook feedback: Are we done now?", meta=True),
        BLOCKED,
    ]
    assert status.read(_session(tmp_path, records), alive=True, now=NOW).kind == "working"


def test_a_settled_turn_is_finished_with_its_reply(tmp_path: Path) -> None:
    run = _session(tmp_path, [_user("do it"), _reply("All shipped."), DONE])
    view = status.read(run, alive=True, now=NOW)
    assert (view.kind, view.text, view.session_id) == ("finished", "All shipped.", "s1")


PANE = """● I've set up a watch that reports each new commit on origin/main.
✻ Waiting for 8 background agents to finish
────────────────────────────────────────
❯ 
────────────────────────────────────────
  [Opus 5.5] ~/.cache/todoImplementer/1a0b134a-0/wt | 43t/676k/ctx 45k
"""


def test_1a0b134a_a_turn_that_waits_on_background_agents_is_working(tmp_path: Path) -> None:
    """kuhy, 2026-12-22: "if it is not done yet why does it show in done": 9 agents ran, the card said done."""
    run = _session(tmp_path, [_user("go"), _reply("Not done yet: 50 ideas are left."), DONE])
    assert status.read(run, alive=True, now=NOW, screen=lambda: PANE).kind == "working"
    idle = PANE.replace("✻ Waiting for 8 background agents to finish", "✻ Cooked for 2m 3s")
    assert status.read(run, alive=True, now=NOW, screen=lambda: idle).kind == "finished"
    assert status.background("✻ 1 background task\n")


def test_21b9c44a_the_agent_switcher_is_no_background_work(tmp_path: Path) -> None:
    """kuhy, 2026-12-22: "it thinks this particular session is in progress still": `← 4 agents` on all."""
    run = _session(tmp_path, [_user("go"), _reply("All shipped."), DONE])
    footer = PANE.replace("✻ Waiting for 8 background agents to finish", "✻ Baked for 16m 59s · done 17:51")
    footer += "  ⏵⏵ bypass permissions on (shift+tab to cycle) · ← 4 agents\n"
    assert not status.background(footer)
    assert status.read(run, alive=True, now=NOW, screen=lambda: footer).kind == "finished"


NOTICE = _user("<task-notification>\n<status>completed</status>\n</task-notification>")
REFUSED = {"type": "system", "subtype": "informational"}
REFUSED["content"] = "UserPromptSubmit operation blocked by hook:\n[command hook 1]: context 120k >= 120k cap"


@pytest.mark.parametrize(
    ("after", "kind"),
    [
        ([NOTICE, _reply("The build is green, next the phone.")], "working"),
        ([NOTICE], "working"),  # Claude still thinks
        ([{**_user("a word from 21b9c44a-0", meta=True), "origin": {"kind": "peer"}}], "working"),
        ([_user("<command-name>/verify</command-name>"), _reply("On it.")], "working"),
        ([NOTICE, _reply("All shipped."), DONE], "finished"),
        ([NOTICE, REFUSED, REFUSED], "finished"),  # the cap refused it: no turn runs
        ([_user("<command-name>/model</command-name>")], "finished"),  # a local command starts none
    ],
)
def test_60082af4_a_turn_nobody_typed_is_working(tmp_path: Path, after: list[dict[str, Any]], kind: str) -> None:
    """kuhy, 2026-12-27: "says its done and it is in done column but it is actively working"."""
    run = _session(tmp_path, [_user("go"), _reply("The build runs."), DONE, *after])
    assert status.read(run, alive=True, now=NOW).kind == kind


def test_a_fresh_write_is_still_working(tmp_path: Path) -> None:
    run = _session(tmp_path, [_user("do it"), _reply("All shipped."), DONE], age=2.0)
    assert status.read(run, alive=True, now=NOW).kind == "working"


def test_a_reply_that_hands_him_steps_needs_him(tmp_path: Path) -> None:
    reply = "Pushed.\n\nWhat you need to do:\n1. Log in at the bank\n2. Tap Approve\n"
    view = status.read(_session(tmp_path, [_user("pay"), _reply(reply), DONE]), alive=True, now=NOW)
    assert view.kind == "needs"
    assert "Log in at the bank" in view.text


def test_a_permission_prompt_needs_him(tmp_path: Path) -> None:
    note = {
        "type": "permission_prompt",
        "message": "Claude needs your permission to use Bash",
        "at": NOW - 30,
    }
    run = _session(tmp_path, [_user("do it"), _reply("running")], notification=note)
    assert status.read(run, alive=True, now=NOW).kind == "permission"


def _no(*, prompt: bool) -> list[dict[str, Any]]:
    """What 2.1.358 writes when a running call stops: by No at a permission prompt, or by Escape (2026-12-24)."""
    call = {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": "Bash"}]}}
    refused = {"type": "tool_result", "tool_use_id": "t1", "content": "The user doesn't want to proceed"}
    return [
        _user("do it"),
        call,
        *([{"type": "declined-call", "call": {"id": "t1", "name": "Bash"}}] if prompt else []),
        {"type": "user", "message": {"role": "user", "content": [refused]}},
        {"type": "user", "message": {"content": [{"type": "text", "text": lastturn.INTERRUPTED}]}},
        {"type": "last-prompt"},
    ]


def test_2ed6252f_his_no_to_a_command_leaves_claude_waiting_for_him(tmp_path: Path) -> None:
    run = _session(tmp_path, _no(prompt=True))
    view = status.read(run, alive=True, now=NOW)
    assert (view.kind, view.text) == ("needs", status.DECLINED)
    assert lastturn.declined(view.transcript) and not lastturn.open_turn(view.transcript)


def test_a_message_after_his_no_is_a_new_turn(tmp_path: Path) -> None:
    run = _session(tmp_path, [*_no(prompt=True), _user("use ls instead")])
    assert status.read(run, alive=True, now=NOW).kind == "working"


def test_escape_stays_the_overseers_to_read(tmp_path: Path) -> None:
    run = _session(tmp_path, _no(prompt=False))
    assert status.read(run, alive=True, now=NOW).kind == "working"


def test_the_plan_limit(tmp_path: Path) -> None:
    limit = _reply("You've hit your weekly limit · resets 10am", isApiErrorMessage=True, error="rate_limit")
    view = status.read(_session(tmp_path, [_user("do it"), limit]), alive=True, now=NOW)
    assert view.kind == "limit"


def test_a_limit_the_session_went_on_from_is_working(tmp_path: Path) -> None:
    """Seen live on 1a0b134a-0: the reset's auto-continue is a meta prompt; the card kept "plan limit"."""
    limit = _reply("You've hit your weekly limit · resets 10am", isApiErrorMessage=True, error="rate_limit")
    resumed = _user("Your claude.ai usage limit has reset. Continue the task.", meta=True)
    records = [_user("do it"), limit, resumed, _reply("Picking up where I left off.")]
    assert status.read(_session(tmp_path, records), alive=True, now=NOW).kind == "working"
    (tmp_path / "w").mkdir()
    waiting = [_user("do it"), limit, _user("<task-notification>bg done</task-notification>")]
    assert status.read(_session(tmp_path / "w", waiting), alive=True, now=NOW).kind == "limit"


def test_8c36dae9_a_next_session_stuck_at_a_dialog_is_blocked(tmp_path: Path) -> None:
    """kuhy, 2026-12-24: "another waiting with seemingly no reason": it said done, the pane asked for trust."""
    asks = "Trust this repository?\n────\n❯ 1. No, exit\n  2. Yes, I trust it"
    records = [_user("go"), _reply("Tests are queued."), DONE]
    run = _session(tmp_path, records, age=600, ended_at=NOW - 60)
    view = status.read(run, alive=True, now=NOW, screen=lambda: asks)
    assert (view.kind, view.text) == ("blocked", "Trust this repository?\n❯ 1. No, exit\n2. Yes, I trust it")
    assert status.read(run, alive=True, now=NOW - 40, screen=lambda: asks).kind == "finished"  # 20 s: starting
    assert status.read(run, alive=False, now=NOW, screen=lambda: asks).kind == "ended"


def test_a_dead_pane_is_ended(tmp_path: Path) -> None:
    run = _session(tmp_path, [_user("do it")], last_message="bye")
    assert status.read(run, alive=False, now=NOW).kind == "ended"


def test_needs_ignores_quoted_and_fenced_text() -> None:
    assert needs.lines('I removed the "What you need to do" header.\n```\n1. Log in\n2. Tap\n```') == []
    assert needs.lines("A: plug the Pixel in") == ["A: plug the Pixel in"]
    assert needs.lines("Manual steps already minimal.")


def test_a_heading_brings_the_steps_under_it_as_written() -> None:
    """Seen live on a5f05d17-0: the card showed only "**Manual steps (only one):**", not the step."""
    reply = (
        "C7 is done.\n\n**Manual steps (only one):**\n"
        '1. Add the screen-locker todo note. Text: "Screen locker: grace +3 h."\n```\nmake x\n```\n\nBye.'
    )
    assert needs.lines(reply) == [
        "**Manual steps (only one):**",
        '1. Add the screen-locker todo note. Text: "Screen locker: grace +3 h."',
        "```",
        "make x",
        "```",
    ]


def test_the_hook_writes_term_json_and_follows_a_handoff(tmp_path: Path) -> None:
    env = {**os.environ, "TODOIMPL_RUN_DIR": str(tmp_path), "TMUX": ""}
    for event in (
        {
            "hook_event_name": "SessionStart",
            "session_id": "a",
            "transcript_path": "/t/a.jsonl",
            "source": "startup",
        },
        {"hook_event_name": "UserPromptSubmit", "session_id": "a"},
        {
            "hook_event_name": "SessionStart",
            "session_id": "b",
            "transcript_path": "/t/b.jsonl",
            "source": "startup",
        },
        {"hook_event_name": "Notification", "notification_type": "permission_prompt", "message": "m"},
    ):
        subprocess.run([sys.executable, HOOK], input=json.dumps(event), text=True, env=env, check=True)
    data = status.read_term(tmp_path)
    assert (data["session_id"], data["transcript"]) == ("b", "/t/b.jsonl")
    assert data["notification"]["type"] == "permission_prompt"


def test_the_hook_does_nothing_outside_a_card(tmp_path: Path) -> None:
    env = {k: v for k, v in os.environ.items() if k != "TODOIMPL_RUN_DIR"}
    done = subprocess.run([sys.executable, HOOK], input="{}", text=True, env=env, cwd=tmp_path, check=False)
    assert done.returncode == 0
    assert list(tmp_path.iterdir()) == []


def test_the_start_line_is_his_wrapper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(host, "SOCKET", "todoimpl")  # the live name; the tests' guard gives each its own
    line = host.claude_line(tmp_path / "p.md", model="claude-opus-5-5")
    assert (
        line == f'claude --model claude-opus-5-6 "$(<{tmp_path / "p.md"})"'
    )  # an old pin runs the newest Opus
    argv = host.start_argv("abc-0", tmp_path, tmp_path, line)
    assert argv[:4] == ["new-session", "-d", "-s", "ti-abc-0"]
    assert "TODOIMPL_RUN_DIR=" + str(tmp_path) in argv
    assert any(a.startswith("zsh -ic ") for a in argv)
    assert argv[-7:] == [";", "set-option", "-w", "-t", "=ti-abc-0:", "remain-on-exit", "on"]
    assert (
        host.claude_line(None, resume="s1", text="it's plugged in")
        == "claude --resume s1 'it'\"'\"'s plugged in'"
    )
    assert host.attach_command("abc-0") == "tmux -L todoimpl attach -t '=ti-abc-0'"
    assert host.attach_command("abc-0", ssh="pc") == (
        "ssh -t pc 'tmux -L todoimpl attach -t '\"'\"'=ti-abc-0'\"'\"''"
    )
    for shell in ("zsh", "bash"):  # the copied line runs as typed in his shell, `=` included
        argv = subprocess.run(
            [shell, "-fc", f"printf '%s\\n' {host.attach_command('abc-0')}"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        assert argv == ["tmux", "-L", "todoimpl", "attach", "-t", "=ti-abc-0"]


def test_term_on_empty_switches_every_card_and_a_list_only_its_cards(tmp_path: Path) -> None:
    assert not driver.enabled(tmp_path, "a-0")
    (tmp_path / driver.SWITCH).touch()
    assert driver.enabled(tmp_path, "a-0")
    (tmp_path / driver.SWITCH).write_text("b-0\nc-1\n", encoding="utf-8")
    assert not driver.enabled(tmp_path, "a-0")
    assert driver.enabled(tmp_path, "c-1")


SDK_END = {"type": "system", "subtype": "stop_hook_summary", "entrypoint": "sdk-py", "hookErrors": []}


def test_a_credit_session_turn_ends_at_its_stop_summary(tmp_path: Path) -> None:
    """The Agent SDK writes no turn_duration (term/creditrepl.py, kuhy 2026-12-20): its Stop summary ends it."""
    run = _session(tmp_path, [_user("do it"), _reply("PONG"), SDK_END])
    view = status.read(run, alive=True, now=NOW)
    assert (view.kind, view.text) == ("finished", "PONG")


def test_a_credit_session_sent_on_by_a_stop_hook_stays_working(tmp_path: Path) -> None:
    records = [_user("do it"), _reply("done"), {**SDK_END, "hookErrors": ["Are we done now?"]}]
    assert status.read(_session(tmp_path, records), alive=True, now=NOW).kind == "working"
    records = [_user("do it"), _reply("done"), SDK_END, _user("next")]
    (tmp_path / "b").mkdir()
    assert status.read(_session(tmp_path / "b", records), alive=True, now=NOW).kind == "working"
