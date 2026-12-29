"""Send into a claude in kuhy's own terminal: the board takes it over into its tmux (sessions/takeover.py).

kuhy (2026-12-19): "i dont care that session started or is running in terminator on pc, todo implementer from
phone should be able to access it and send stuff to it".
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import pytest
import sessfix as fx
from todoimpl.runner import launch
from todoimpl.sessions import live, phonestore, phoneturn, sendguard, takeover, termsession, where
from todoimpl.sessions.parse import Session
from todoimpl.term import host, keys, opener

if TYPE_CHECKING:
    from pathlib import Path

PID, MCP, SHELL = 4242, 4243, 4244
ARGS = ["claude", "--system-prompt-file", "/p", "--model", "claude-opus-5-5", "--name", "cont-auto-x", "Implement /h"]


def _proc(tmp_path: Path, status: str = "idle", kids: dict[int, list[str]] | None = None) -> takeover.Proc:
    """A fake /proc with the claude at PID (its MCP server under it) and its session file."""
    root, files = tmp_path / "proc", tmp_path / "sessions"
    files.mkdir(parents=True, exist_ok=True)
    (files / f"{PID}.json").write_text(json.dumps({"pid": PID, "status": status}), encoding="utf-8")
    kids = {MCP: ["/usr/bin/python3", "/home/k/.claude/scripts/gmail_mcp.py"]} if kids is None else kids
    for pid, args in {PID: ARGS, **kids}.items():
        (root / str(pid) / "task" / str(pid)).mkdir(parents=True)
        (root / str(pid) / "cmdline").write_bytes(b"\0".join(a.encode() for a in args) + b"\0")
        (root / str(pid) / "stat").write_text(f"{pid} (x) S 1 0", encoding="utf-8")
    (root / str(PID) / "task" / str(PID) / "children").write_text(" ".join(map(str, kids)), encoding="utf-8")
    return takeover.Proc(root, lambda: files)


def test_only_a_claude_that_does_nothing_is_taken_over(tmp_path: Path) -> None:
    assert takeover.blocker(PID, "Terminator", _proc(tmp_path)) is None  # idle, only its MCP server under it
    working = "Claude is working in Terminator on the PC: Send takes it over once it stops"
    assert takeover.blocker(PID, "Terminator", _proc(tmp_path / "b", "busy")) == working
    assert takeover.blocker(PID, "Terminator", _proc(tmp_path / "s", "shell")) == working
    asks = "Claude waits at a question in Terminator on the PC: answer it there"
    assert takeover.blocker(PID, "Terminator", _proc(tmp_path / "q", "waiting")) == asks
    bash = {SHELL: ["/usr/bin/zsh", "-c", "source snapshot.sh && make test"]}
    assert takeover.blocker(PID, "Terminator", _proc(tmp_path / "z", kids=bash)) == working  # a background command
    watcher = {SHELL: ["/usr/bin/python3", "/home/k/.claude/scripts/agent_watchdog.py", "watch"]}
    assert takeover.blocker(PID, "Terminator", _proc(tmp_path / "w", kids=watcher)) == working  # a subagent runs
    assert takeover.blocker(None, "kitty") == "it runs in kitty on the PC: type there"  # no pid: only named


def test_the_model_it_ran_with_goes_on() -> None:
    assert takeover.model_of(ARGS) == "claude-opus-5-5"
    assert takeover.model_of(["claude", "--model=claude-sonnet-5"]) == "claude-sonnet-5"
    assert takeover.model_of(["claude"]) is None


@pytest.fixture
def tmux(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Record what the takeover asks of tmux, the window opener and the kill."""
    seen: dict[str, Any] = {"started": [], "typed": [], "opened": [], "killed": []}
    monkeypatch.setattr(host, "alive", lambda card: card in seen["live"])
    seen["live"] = set()
    monkeypatch.setattr(host, "start", lambda card, cwd, run_dir, line: seen["started"].append((card, str(cwd), line)))
    monkeypatch.setattr(keys, "send", lambda card, text: seen["typed"].append((card, text)))
    monkeypatch.setattr(opener, "display", lambda: ":0")
    monkeypatch.setattr(opener, "open_window", lambda card: seen["opened"].append(card))
    monkeypatch.setattr(takeover, "stop", lambda pid, proc: seen["killed"].append(pid) or True)
    monkeypatch.setattr(takeover, "tell", lambda tty, card: None)
    return seen


def test_move_ends_it_and_resumes_it_in_the_boards_tmux_with_the_text(tmp_path: Path, tmux: dict[str, Any]) -> None:
    done = takeover.move(fx.SID, "/home/k/src/cs2-coach", PID, "Terminator", "fit it on one screen", _proc(tmp_path))
    card = f"s-{fx.SID[:8]}"
    assert done == f"Moved from Terminator to ti-{card} and sent."
    assert tmux["killed"] == [PID]
    assert tmux["started"] == [
        (card, "/home/k/src/cs2-coach", f"claude --model claude-opus-5-6 --resume {fx.SID} 'fit it on one screen'")
    ]
    assert tmux["opened"] == [card]  # the PC view goes on in a window on his display
    tmux["live"].add(card)  # a second send a moment later is a paste into the pane it moved to
    assert takeover.move(fx.SID, "/x", PID, "Terminator", "again", _proc(tmp_path / "2")) == "Sent."
    assert tmux["typed"] == [(card, "again")]
    assert tmux["killed"] == [PID]


def test_move_refuses_a_working_claude_and_never_ends_it(tmp_path: Path, tmux: dict[str, Any]) -> None:
    with pytest.raises(RuntimeError, match="Claude is working in Terminator"):
        takeover.move(fx.SID, "/x", PID, "Terminator", "go", _proc(tmp_path, "busy"))
    assert not tmux["killed"]
    assert not tmux["started"]


def test_an_ssh_claude_moves_with_no_window_on_the_pc(tmp_path: Path, tmux: dict[str, Any]) -> None:
    takeover.move(fx.SID, "/x", PID, "ssh", "go", _proc(tmp_path))
    assert tmux["started"]
    assert not tmux["opened"]


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "board"
    root.mkdir()
    monkeypatch.setenv("TODOIMPL_HOME", str(root))
    monkeypatch.setattr(sendguard, "gate", lambda *_a: None)
    return root


def test_the_phone_send_takes_a_terminator_claude_over(
    sysroot: Path, home: Path, tmux: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The screenshot's case: a `cont-auto-` session in an old Terminator shell, idle, the phone sends to it."""
    (sysroot / fx.CWD.lstrip("/")).mkdir(parents=True)
    fx.write(fx.projects_dir(sysroot), fx.session("DONE: ok"))
    monkeypatch.setattr(live, "running", lambda *_a: {fx.SID: "idle"})
    monkeypatch.setattr(live, "processes", lambda *_a: {fx.SID: (PID, "idle")})
    monkeypatch.setattr(where, "panes", dict)
    monkeypatch.setattr(where, "of", lambda pid, panes: where.Place("Terminator"))
    monkeypatch.setattr(takeover, "PROC", _proc(tmp_path))
    monkeypatch.setattr(launch, "start", lambda *_a: pytest.fail("no headless turn"))
    session = Session(fx.SID, fx.CWD, "t", "done", None, "", "", 0, "")
    assert sendguard.reason(session, sendguard.context({fx.SID: "idle"}, {}), None) is None
    sent = phoneturn.send(fx.SID, "should fit in the screen")
    assert sent.ok, sent.summary
    assert [line for _, _, line in tmux["started"]] == [
        f"claude --model claude-opus-5-6 --resume {fx.SID} 'should fit in the screen'"
    ]
    monkeypatch.setattr(takeover, "PROC", _proc(tmp_path / "busy", "busy"))
    refused = phoneturn.send(fx.SID, "more")
    assert refused.refused
    assert refused.summary.startswith("Claude is working in Terminator")
    assert phonestore.load()[fx.SID]["state"] == phonestore.FAILED  # its tile names why


def test_the_board_drawer_send_takes_it_over_too(
    sysroot: Path, tmp_path: Path, tmux: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    (sysroot / fx.CWD.lstrip("/")).mkdir(parents=True)
    session = Session(fx.SID, fx.CWD, "t", "untagged", None, "", "", 0, "")
    monkeypatch.setattr(takeover, "PROC", _proc(tmp_path))
    his = termsession.Live("idle", where.Place("Terminator"), PID)
    assert termsession.send_reason(session, his, None) is None
    monkeypatch.setattr(termsession.api, "scan_all", lambda: {fx.SID: session})
    monkeypatch.setattr(termsession, "lives", lambda: {fx.SID: his})
    monkeypatch.setattr(termsession, "_unmark", lambda _sid: None)
    done = termsession.send(fx.SID, "go on")
    assert (done.ok, done.summary) == (True, f"Moved from Terminator to ti-s-{fx.SID[:8]} and sent.")
