"""T2687: an Opus babysitter keeps the automatic note and every umbrella running or done (`babysit/loop.py`)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import pytest
from todoimpl.babysit import host, loop, prompt
from todoimpl.board.state import RunState, run_dir, save
from todoimpl.errors import onenote
from todoimpl.runner import launch
from todoimpl.service.cards import CardTask, card_tasks
from todoimpl.todo_mcp.model import Task

if TYPE_CHECKING:
    from pathlib import Path

AUTO = onenote.text([onenote.entry("kuhyx/a", "Fix a", "Error: x\nError-Signature: a:1")]).partition("\n")[2]
KUHYS = "Umbrella: per-repo\n- [ ] kuhyx/a (aaaa1111)\n## kuhyx/a (aaaa1111)\nAdd a dark mode."


def _card(body: str, id8: str = "abcd1234") -> CardTask:
    (card,) = card_tasks(Task(id8, "a note", body, None, "todo", "low", None))
    return card


class Starter:
    def __init__(self) -> None:
        self.started: list[tuple[str, Any]] = []

    def start(self, card: str, *, auto_ship: bool | None = None, extra: dict[str, Any] | None = None) -> None:
        del extra
        self.started.append((card, auto_ship))


@pytest.fixture(autouse=True)
def _no_git(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(loop, "drop_worktree", lambda _wt: None)
    monkeypatch.setattr(launch, "direct", lambda: True)


def test_t2687_watched_and_why() -> None:
    auto, kuhys = _card(AUTO), _card(KUHYS)
    assert loop.watched(auto) and loop.watched(kuhys)
    assert not loop.watched(_card("Add a dark mode."))
    assert [loop.backoff(n) for n in (0, 1, 2, 3, 4, 9)] == [
        1200.0,
        1200.0,
        3600.0,
        10800.0,
        21600.0,
        21600.0,
    ]


def test_t2687_why_names_what_is_stuck(tmp_path: Path) -> None:
    auto, kuhys = _card(AUTO), _card(KUHYS, "eeee5555")
    assert "never started" in (loop.why(tmp_path, auto, gate_open=True) or "")
    assert loop.why(tmp_path, auto, gate_open=False) is None  # the plan is out: nothing could run it
    assert loop.why(tmp_path, kuhys, gate_open=True) is None  # kuhy starts his own umbrella
    for stage in ("implement", "shipped", "paused_limit", "paused_retry"):
        save(run_dir(tmp_path, auto.id), RunState(task_id=auto.id, stage=stage))
        assert loop.why(tmp_path, auto, gate_open=True) is None, stage
    save(run_dir(tmp_path, auto.id), RunState(task_id=auto.id, stage="failed", error="no origin/main"))
    assert "no origin/main" in (loop.why(tmp_path, auto, gate_open=True) or "")
    save(run_dir(tmp_path, kuhys.id), RunState(task_id=kuhys.id, stage="cancelled"))
    assert loop.why(tmp_path, kuhys, gate_open=True) is None  # kuhy stopped it: his choice
    save(run_dir(tmp_path, auto.id), RunState(task_id=auto.id, stage="cancelled"))
    assert loop.why(tmp_path, auto, gate_open=True) is not None


def _sitter(
    tmp_path: Path, cards: list[CardTask], now: list[float]
) -> tuple[loop.Babysitter, list[str], Starter]:
    launched: list[str] = []

    def launcher(_folder: Path, card: str, brief: str) -> str | None:
        assert prompt.VERDICT in brief and card in brief
        launched.append(card)
        return None

    starter = Starter()
    sitter = loop.Babysitter(
        tmp_path, cards=lambda: cards, starter=starter, gate=lambda _r, _n: True, launcher=launcher,
        clock=lambda: now[0],
    )  # fmt: skip
    return sitter, launched, starter


def _end(tmp_path: Path, card: str, verdict: str) -> None:
    folder = tmp_path / loop.DIR / card
    (folder / host.STREAM).write_text(json.dumps({"type": "result", "result": f"done\n{verdict}"}) + "\n")
    (folder / host.EXIT).write_text(json.dumps({"code": 0}))


def test_t2687_a_stuck_card_gets_a_session_after_the_grace_and_a_retry_after_it(tmp_path: Path) -> None:
    auto = _card(AUTO)
    save(run_dir(tmp_path, auto.id), RunState(task_id=auto.id, stage="failed", error="boom"))
    now = [1000.0]
    sitter, launched, starter = _sitter(tmp_path, [auto], now)
    sitter.tick()
    assert launched == []  # the board's own revive goes first
    now[0] += loop.GRACE
    sitter.tick()
    assert launched == [auto.id]
    sitter.tick()
    assert launched == [auto.id]  # one session at a time per card
    _end(tmp_path, auto.id, "BABYSIT: fixed the base branch")
    sitter.tick()
    assert starter.started == [(auto.id, True)]  # the board retries the card
    state = json.loads((tmp_path / loop.DIR / auto.id / loop.STATE).read_text())
    assert state["next"] == now[0] + loop.backoff(1) and state["verdict"] == "BABYSIT: fixed the base branch"
    sitter.tick()
    assert launched == [auto.id]  # it waits its backoff
    save(run_dir(tmp_path, auto.id), RunState(task_id=auto.id, stage="implement"))
    sitter.tick()
    assert json.loads((tmp_path / loop.DIR / auto.id / loop.STATE).read_text()) == {}  # running: from zero


def test_t2687_a_needs_kuhy_verdict_is_not_retried(tmp_path: Path) -> None:
    auto = _card(AUTO)
    save(run_dir(tmp_path, auto.id), RunState(task_id=auto.id, stage="failed", error="boom"))
    now = [1000.0 + loop.GRACE]
    sitter, launched, starter = _sitter(tmp_path, [auto], now)
    (tmp_path / loop.DIR / auto.id).mkdir(parents=True)
    (tmp_path / loop.DIR / auto.id / loop.STATE).write_text(json.dumps({"since": 1000.0}))
    sitter.tick()
    assert launched == [auto.id]
    _end(tmp_path, auto.id, "BABYSIT: needs kuhy: plug the Pixel in")
    sitter.tick()
    assert starter.started == []
    state = json.loads((tmp_path / loop.DIR / auto.id / loop.STATE).read_text())
    assert state["next"] == now[0] + loop.BACKOFF[-1]


def test_t2687_at_most_max_live_sessions(tmp_path: Path) -> None:
    cards = [_card(AUTO, f"abcd000{n}") for n in range(loop.MAX_LIVE + 1)]
    for card in cards:
        save(run_dir(tmp_path, card.id), RunState(task_id=card.id, stage="failed", error="boom"))
        (tmp_path / loop.DIR / card.id).mkdir(parents=True)
        (tmp_path / loop.DIR / card.id / loop.STATE).write_text(json.dumps({"since": 1.0}))
    sitter, launched, _starter = _sitter(tmp_path, cards, [loop.GRACE + 1.0])
    sitter.tick()
    assert len(launched) == loop.MAX_LIVE


def test_t2687_last_line_reads_the_verdict(tmp_path: Path) -> None:
    stream = tmp_path / "s.jsonl"
    assert loop.last_line(stream) == ""
    stream.write_text("not json\n" + json.dumps({"type": "result", "result": "x\nBABYSIT: fixed y\n"}) + "\n")
    assert loop.last_line(stream) == "BABYSIT: fixed y"
    assert loop.unit_name("ab/cd-0") == "todoimpl-babysit-ab_cd-0"


def test_t2687_the_host_records_how_the_session_ended(tmp_path: Path) -> None:
    spec = {
        "argv": ["sh", "-c", "echo hi"],
        "cwd": str(tmp_path),
        "env": {"PATH": "/usr/bin:/bin"},
        "timeout": 30,
    }
    (tmp_path / host.INVOKE).write_text(json.dumps(spec))
    assert host.main(tmp_path) == 0
    assert not (tmp_path / host.INVOKE).exists()  # the invocation (its env) is gone once read
    assert json.loads((tmp_path / host.EXIT).read_text())["code"] == 0
    assert (tmp_path / host.STREAM).read_text().strip() == "hi"
    assert host.main(tmp_path) == 2  # no invocation


def test_t2687_the_brief_skips_the_issue_log_beside_the_children(tmp_path: Path) -> None:
    """`children/free-issues.jsonl` is no child: the brief once crashed every babysitter tick on it."""
    kids = run_dir(tmp_path, "aaaa1111-0") / "children"
    save(kids / "aaaa1111-1", RunState(task_id="aaaa1111-1", stage="failed", repo="kuhyx/tutor", error="boom"))
    (kids / "free-issues.jsonl").write_text("{}\n", encoding="utf-8")
    text = prompt.brief(tmp_path, "aaaa1111-0", "title", "why", tmp_path)
    assert "aaaa1111-1 kuhyx/tutor: stage failed" in text


def test_t2687_the_brief_skips_a_child_the_record_dropped(tmp_path: Path) -> None:
    """logo-review was dropped as archived, yet its failed run dir kept it in the babysitter's brief."""
    folder = run_dir(tmp_path, "aaaa1111-0")
    kids = folder / "children"
    save(kids / "aaaa1111-1", RunState(task_id="aaaa1111-1", stage="failed", repo="kuhyx/tutor", error="boom"))
    save(kids / "aaaa1111-2", RunState(task_id="aaaa1111-2", stage="failed", repo="kuhyx/gone", error="no main"))
    record = {"kids": [{"id": "aaaa1111-1", "repo": "kuhyx/tutor", "title": "t", "done": False}]}
    save(folder, RunState(task_id="aaaa1111-0", stage="failed", extra={"umbrella": record}))
    text = prompt.brief(tmp_path, "aaaa1111-0", "title", "why", tmp_path)
    assert "aaaa1111-1 kuhyx/tutor" in text
    assert "kuhyx/gone" not in text
