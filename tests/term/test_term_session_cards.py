"""kuhy's own sessions as board cards (board/sessioncards.py, sessions/where.py, sessions/termsession.py)."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import pytest
from todoimpl.board import sessioncards
from todoimpl.sessions import live, termsession, where
from todoimpl.sessions.chain import Chains
from todoimpl.sessions.parse import Session
from todoimpl.sessions.started import started
from todoimpl.term import capped, host, opener

from test_term_asking import pane

if TYPE_CHECKING:
    from pathlib import Path

SID = "11111111-2222-4333-8444-555555555555"


def _session(cwd: str, *, status: str = "untagged", reply: str = "All done.", user: str = "go") -> Session:
    return Session(
        id=SID,
        cwd=cwd,
        title="t",
        status=status,
        last_ts="2026-12-14T08:00:00.000Z",
        last_user=user,
        last_assistant=reply,
        mtime_ns=0,
        path="/x",
        ended=True,
    )


def _proc(root: Path, chain: list[tuple[int, str, int]]) -> Path:
    """Write /proc/<pid>/stat for each (pid, comm, ppid)."""
    for pid, comm, ppid in chain:
        (root / str(pid)).mkdir(parents=True)
        (root / str(pid) / "stat").write_text(f"{pid} ({comm}) S {ppid} 0 0 0", encoding="utf-8")
    return root


def test_where_names_the_terminal_up_the_parent_chain(tmp_path: Path) -> None:
    proc = _proc(tmp_path, [(50, "claude", 40), (40, "zsh", 30), (30, "terminator", 1)])
    assert where.of(50, {}, proc) == where.Place("Terminator")


def test_where_finds_the_board_pane_first_and_its_key(tmp_path: Path) -> None:
    proc = _proc(tmp_path, [(50, "claude", 40), (40, "zsh", 30), (30, "tmux: server", 1)])
    place = where.of(50, {40: "ti-s-11111111"}, proc)
    assert place == where.Place("tmux", "ti-s-11111111")
    assert place.card == "s-11111111"
    assert termsession.own(place.card)
    assert not termsession.own("d039860d-0")  # a board card's own pane


def test_where_falls_back_to_a_terminal_when_the_chain_names_none(tmp_path: Path) -> None:
    proc = _proc(tmp_path, [(50, "claude", 40), (40, "zsh", 1)])
    assert where.of(50, {}, proc) == where.Place(where.OTHER)


def test_send_goes_into_a_board_pane_or_a_dead_session_never_his_terminal(tmp_path: Path) -> None:
    session = _session(str(tmp_path))
    his = termsession.Live("idle", where.Place("Terminator"))
    ours = termsession.Live("busy", where.Place("tmux", "ti-s-11111111"))
    assert termsession.send_reason(session, his, None) == "it runs in Terminator on the PC: type there"
    assert termsession.send_reason(session, ours, None) is None  # a paste, queued mid-turn
    assert termsession.send_reason(session, None, None) is None  # a resume in ti-s-<id8>
    assert termsession.send_reason(session, None, "next one") == "it went on in next one"
    gone = _session(str(tmp_path / "gone"))
    assert termsession.send_reason(gone, None, None) == f"its folder {tmp_path / 'gone'} no longer exists"


def test_b6f1e5cb_send_from_the_board_says_no_to_the_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ours = termsession.Live("waiting", where.Place("tmux", "ti-s-11111111"), 7)
    monkeypatch.setattr(termsession.api, "scan_all", lambda: {SID: _session(str(tmp_path))})
    monkeypatch.setattr(termsession, "lives", lambda: {SID: ours})
    monkeypatch.setattr(termsession.shellpane, "held", lambda _card: False)
    did: list[tuple[str, ...]] = []
    monkeypatch.setattr(termsession.asking, "dismiss", lambda card: did.append(("no", card)))
    monkeypatch.setattr(termsession.keys, "send", lambda card, text: did.append(("type", card, text)))
    assert termsession.send(SID, "then do it").ok
    assert did == [("type", "s-11111111", "then do it"), ("no", "s-11111111")]


def test_open_only_shows_a_board_hosted_session_with_a_display(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(opener, "display", lambda: ":0")
    assert termsession.open_reason(None) == "its claude is not running: Send resumes it"
    assert (
        termsession.open_reason(termsession.Live("idle", where.Place("kitty")))
        == "it runs in kitty on the PC"
    )
    ours = termsession.Live("idle", where.Place("tmux", "ti-s-11111111"))
    assert termsession.open_reason(ours) is None
    monkeypatch.setattr(opener, "display", lambda: None)
    assert termsession.open_reason(ours) == opener.NO_DISPLAY


def test_a_board_card_session_is_never_one_of_his(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(termsession, "run_root", lambda: tmp_path)
    assert termsession.board_card(_session(str(tmp_path / "d039860d-0" / "wt")), None)
    assert termsession.board_card(_session("/home/kuhy/src/x"), where.Place("tmux", "ti-d039860d-0"))
    assert not termsession.board_card(_session("/home/kuhy/src/x"), where.Place("tmux", "ti-s-11111111"))
    assert not termsession.board_card(_session("/home/kuhy/src/x"), None)


@pytest.mark.parametrize(
    ("state", "status", "reply", "expected"),
    [
        ("busy", "untagged", "x", "working"),
        ("idle", "untagged", "Committed and pushed.", "finished"),
        ("idle", "untagged", "Manual steps for you:\n1. Plug in the phone\n2. Run adb devices", "needs"),
        ("idle", "question", "Which one?", "needs"),
        (None, "running", "x", "working"),  # a phone turn runs in it
    ],
)
def test_kind_follows_the_terminal_card_rules(
    state: str | None, status: str, reply: str, expected: str
) -> None:
    found = termsession.Live(state, where.Place("Terminator")) if state else None
    what, _ = sessioncards.kind(_session("/x", status=status, reply=reply), found)
    assert what == expected


def test_21b9c44a_a_session_that_hands_off_is_working(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(capped, "HANDOFF_DIR", tmp_path)
    found = termsession.Live("idle", where.Place("Terminator"))
    assert sessioncards.kind(_session("/x"), found)[0] == "finished"
    (tmp_path / f"auto-{SID}.md").write_text("# Continue\n", encoding="utf-8")
    assert sessioncards.kind(_session("/x"), found)[0] == "working"


def test_b6f1e5cb_a_session_at_a_prompt_shows_what_it_asks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It read "says done" in the middle of its work: Claude Code asked if it may remove files (2026-12-29)."""
    session = _session(str(tmp_path), reply="Yes, I think so. I'm saving notes first.")
    screens = {"up": pane("rm -f $O/*.class"), "gone": "● Working"}
    shown = "up"
    monkeypatch.setattr(host, "screen", lambda _card: screens[shown])
    ours = termsession.Live("waiting", where.Place("tmux", "ti-s-11111111"))
    what, line = sessioncards.kind(session, ours)
    assert what == "needs"
    assert line.splitlines()[:2] == [sessioncards.MAY_RUN, "rm -f $O/*.class"]
    shown = "gone"
    assert sessioncards.kind(session, ours) == ("needs", sessioncards.WAITS)
    his = termsession.Live("waiting", where.Place("Terminator"))
    assert sessioncards.kind(session, his) == ("needs", sessioncards.WAITS)


@pytest.mark.parametrize(
    ("status", "state"), [("waiting", "waiting"), ("busy", "busy"), ("idle", "idle"), ("new", "idle")]
)
def test_b6f1e5cb_a_claude_at_a_prompt_is_not_idle(tmp_path: Path, status: str, state: str) -> None:
    (tmp_path / "7").mkdir()
    (tmp_path / "7" / "stat").write_text("7 (claude) S " + " ".join(["0"] * 18) + " 99 0\n")
    (tmp_path / "7" / "cmdline").write_bytes(b"claude\0")
    said = {"pid": 7, "sessionId": SID, "status": status, "procStart": "99"}
    (tmp_path / "7.json").write_text(json.dumps(said))
    assert live.processes(tmp_path, tmp_path) == {SID: (7, state)}


def test_a_card_carries_where_it_runs_and_the_attach_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(opener, "display", lambda: ":0")

    class _Chains:
        def title(self, sid: str) -> str:
            del sid
            return "root title"

        def root(self, sid: str) -> None:
            del sid

        def continued_by(self, sid: str) -> dict[str, Any] | None:
            del sid

    ours = termsession.Live("busy", where.Place("tmux", "ti-s-11111111"))
    card = sessioncards.card(_session(str(tmp_path), user="first\nsecond line"), ours, _Chains())  # type: ignore[arg-type]
    assert card["column"] == "running"
    assert card["current"] == "second line"
    assert card["title"] == "root title"
    assert card["attach_command"] == host.attach_command("s-11111111")
    assert card["send_reason"] is None
    assert card["open_reason"] is None
    his = termsession.Live("idle", where.Place("Terminator"))
    card = sessioncards.card(_session(str(tmp_path)), his, _Chains())  # type: ignore[arg-type]
    assert (card["column"], card["kind"], card["attach_command"]) == ("needs_you", "finished", None)


def test_term_routes_check_their_bodies_exactly(monkeypatch: pytest.MonkeyPatch) -> None:
    from todoimpl.http import sessions as route  # noqa: PLC0415 - the route module, only here
    from todoimpl.sessions.result import MutationResult  # noqa: PLC0415

    calls: list[tuple[Any, ...]] = []

    def answer(name: str) -> Any:
        def run(sid: str, *rest: Any) -> MutationResult:
            calls.append((name, sid, *rest))
            return MutationResult(ok=True, refused=False, summary="ok", session=sid)

        return run

    monkeypatch.setattr(termsession, "send", answer("send"))
    monkeypatch.setattr(termsession, "open_window", answer("open"))
    monkeypatch.setattr(termsession, "done", answer("end"))
    assert route._term("open", {"id": SID, "text": "x"}) == "body must be exactly {id, what?}"
    assert route._term("open", {"id": SID, "what": "/etc/passwd"}) == "what must be file or folder"
    assert route._term("end", {"id": "nope"}) == "id must be a session id"
    assert route._term("term", {"id": SID}) == "body must be exactly {id, text, images?}"
    assert route._term("term", {"id": SID, "text": ""}) == f"text must be 1..{route.MAX_TEXT} characters"
    assert isinstance(route._term("term", {"id": SID, "text": "go on"}), dict)
    assert isinstance(route._term("open", {"id": SID}), dict)
    assert isinstance(route._term("end", {"id": SID}), dict)
    assert calls == [("send", SID, "go on", ()), ("open", SID), ("end", SID)]  # (): no images
    assert route.POST_PATH.fullmatch("/api/sessions/term")


def test_done_refuses_a_session_whose_claude_is_busy(monkeypatch: pytest.MonkeyPatch) -> None:
    """kuhy, 2026-12-16: Done waits until the session stops; nothing is marked or killed meanwhile."""
    monkeypatch.setattr(termsession.api, "find", lambda _sid: object())
    monkeypatch.setattr(termsession, "lives", lambda: {SID: termsession.Live("busy", where.Place("tmux", "ti-s-11111111"))})
    kills: list[str] = []
    monkeypatch.setattr(termsession.host, "kill", kills.append)
    got = termsession.done(SID)
    assert (got.ok, got.refused, got.summary) == (False, True, "Claude is still working: Done waits until it stops.")
    assert kills == []


def test_a_session_starts_with_the_first_one_of_its_chain(tmp_path: Path) -> None:
    def talk(ident: str, title: str, *times: str) -> Session:
        path = tmp_path / f"{ident}.jsonl"
        path.write_text('{"type":"mode"}\n' + "".join(f'{{"timestamp":"{t}"}}\n' for t in times), encoding="utf-8")
        return replace(_session("/x"), id=ident, title=title, path=str(path))

    first = talk(SID, "talk", "2026-12-14T08:00:00.000Z", "2026-12-14T09:00:00.000Z")
    second = talk(SID.replace("1", "2"), f"cont-auto-{SID}", "2026-12-14T10:00:00.000Z")
    chains = Chains({s.id: s for s in (first, second)})
    start = datetime(2026, 12, 14, 8, tzinfo=UTC).timestamp()
    assert sessioncards.card(second, None, chains)["started"] == start
    alone = Chains({second.id: second})  # the first one is gone
    assert sessioncards.card(second, None, alone)["started"] == start + 7200
    empty = talk(SID.replace("1", "3"), "new")
    assert started(empty.path) is None
    assert started(str(tmp_path / "gone")) is None
