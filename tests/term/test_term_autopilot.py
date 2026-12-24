"""The automatic note runs on its own: the overseer moves its resting session on (term/autopilot.py, T2687)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from todoimpl.board import autorun
from todoimpl.board import card as card_view
from todoimpl.board import state as store
from todoimpl.board.status import TERM, Status, compute
from todoimpl.credits import route
from todoimpl.errors import onenote
from todoimpl.service import dropping
from todoimpl.service.cards import CardTask
from todoimpl.service.view import ItemView
from todoimpl.term import autopilot, runon
from todoimpl.todo_mcp.items import Item
from todoimpl.usage import hold

NOW = 1_797_000_000.0
CARD = "52aa4dbd-0"
HEAD = "Umbrella: per-repo\nTier: sonnet\nAutomatic: all\n"


def _body(*boxes: tuple[str, bool]) -> str:
    lines = [f"- [{'x' if done else ' '}] kuhyx/kartka ({key})" for key, done in boxes]
    blocks = [f"## kuhyx/kartka ({key})\nFix kartka: slow reader.open [{key}]" for key, _ in boxes]
    return HEAD + "\n".join(lines) + "\n" + "\n".join(blocks)


OPEN = _body(("6bb3e5b5", False), ("1b05a45d", True))
EMPTY = _body(("6bb3e5b5", True), ("1b05a45d", True))


def _card(body: str = OPEN, card: str = CARD) -> CardTask:
    item = Item(card.partition("-")[0], 0, onenote.AUTO.title, body, None, "todo", None)
    return CardTask(card, item.title, body, None, "todo", "low", None, item)


def _run(root: Path, kind: str, *, age: float = 600.0, extra: dict[str, Any] | None = None) -> store.RunState:
    path = root / "t.jsonl"
    path.write_text(json.dumps({"type": "assistant", "message": {"content": "I fixed the first one."}}) + "\n")
    os.utime(path, (NOW - age, NOW - age))
    st = store.RunState(task_id=CARD, stage="term")
    st.extra[TERM] = {"kind": kind, "text": "", "session_id": "s1", "transcript": str(path)}
    st.extra.update(extra or {})
    (root / CARD).mkdir(exist_ok=True)
    store.save(root / CARD, st)
    return st


class Rig:
    """The overseer with every collaborator recorded."""

    def __init__(self, root: Path, reply: str = "Go on with 6bb3e5b5, then close it.") -> None:
        self.sent: list[tuple[str, str]] = []
        self.closed: list[str] = []
        self.halted: list[str] = []
        self.briefs: list[str] = []
        self.reply, self.now, self.close_ok = reply, NOW, True

        def mark(card: str, key: str, value: dict[str, Any] | None) -> None:
            st = store.load(root / card)
            assert st is not None
            st.extra[key] = value
            store.save(root / card, st)

        def decide(prompt: str) -> str:
            self.briefs.append(prompt)
            return self.reply

        def close(card: str) -> bool:
            self.closed.append(card)
            return self.close_ok

        self.pilot = autopilot.Autopilot(
            root, cards=lambda: [], send=lambda c, t: self.sent.append((c, t)), close=close, mark=mark,
            decide=decide, halt=self.halted.append, clock=lambda: self.now,
        )  # fmt: skip
        self.root = root

    def record(self) -> dict[str, Any]:
        st = store.load(self.root / CARD)
        assert st is not None
        return autorun.record(st.extra)


def test_the_marker_is_the_automatic_notes() -> None:
    assert autorun.MARKER == onenote.AUTO.marker
    assert autorun.automatic(OPEN)
    assert not autorun.automatic(OPEN.replace("Automatic: all\n", ""))
    assert [kid.label for kid in autorun.open_boxes(OPEN)] == ["6bb3e5b5-0"]


@pytest.mark.parametrize(
    ("body", "kind", "extra", "want"),
    [
        (OPEN, "finished", {}, Status.WORKING),  # never rests in Finished with a ticket open
        (OPEN, "needs", {}, Status.WORKING),  # the overseer answers, not kuhy
        (OPEN, "ended", {}, Status.WORKING),
        (OPEN, "permission", {}, Status.NEEDS_YOU),
        (OPEN, "limit", {}, Status.PAUSED_LIMIT),
        (EMPTY, "finished", {}, Status.FINISHED),  # the overseer closes it next
        (OPEN, "finished", {autorun.KEY: {"kuhy": "plug the Pixel in"}}, Status.NEEDS_YOU),
        (OPEN.replace("Automatic: all\n", ""), "finished", {}, Status.FINISHED),  # kuhy's own umbrella
    ],
)
def test_status_of_an_automatic_terminal_card(body: str, kind: str, extra: dict[str, Any], want: Status) -> None:
    st = store.RunState(task_id=CARD, stage="term", extra={TERM: {"kind": kind}, **extra})
    assert compute(_card(body), st, live=False, limit_until=None) == want


def test_a_quiet_resting_session_gets_the_overseers_message(tmp_path: Path) -> None:
    _run(tmp_path, "finished")
    rig = Rig(tmp_path)
    assert rig.pilot.look(_card()) == "sent"
    assert rig.sent == [(CARD, "Go on with 6bb3e5b5, then close it.")]
    assert "6bb3e5b5-0" in rig.briefs[0] and "1b05a45d" not in rig.briefs[0]
    assert "I fixed the first one." in rig.briefs[0]
    assert rig.record()["fruitless"] == 1 and rig.record()["open"] == 1


def test_a_working_or_fresh_session_is_left_alone(tmp_path: Path) -> None:
    _run(tmp_path, "working")
    rig = Rig(tmp_path)
    assert rig.pilot.look(_card()) == "working"
    _run(tmp_path, "finished", age=10.0)  # a Stop hook or handoff goes first
    assert rig.pilot.look(_card()) == "working"
    assert rig.sent == []


def test_a_background_agent_writing_keeps_it_working(tmp_path: Path) -> None:
    _run(tmp_path, "finished")
    agents = tmp_path / "t" / "subagents"
    agents.mkdir(parents=True)
    (agents / "agent-1.jsonl").write_text("{}\n")
    os.utime(agents / "agent-1.jsonl", (NOW - 5, NOW - 5))
    rig = Rig(tmp_path)
    assert rig.pilot.look(_card()) == "working"


def test_nudges_with_no_progress_wait_longer_and_progress_resets(tmp_path: Path) -> None:
    _run(tmp_path, "finished")
    rig = Rig(tmp_path)
    assert rig.pilot.look(_card()) == "sent"
    rig.now += 60
    assert rig.pilot.look(_card()) == "waits"  # 10 min after a fruitless nudge
    rig.now += autopilot.backoff(1)
    assert rig.pilot.look(_card()) == "sent"
    assert rig.record()["fruitless"] == 2
    rig.now += 60
    two = _body(("6bb3e5b5", False), ("1b05a45d", False), ("0c3d9aee", False))
    rec = rig.record()
    rig.pilot._mark(CARD, autorun.KEY, {**rec, "open": 4})  # a box closed since: the next goes at once
    assert rig.pilot.look(_card(two)) == "sent"
    assert rig.record()["fruitless"] == 1


def test_wait_sends_nothing(tmp_path: Path) -> None:
    _run(tmp_path, "finished")
    rig = Rig(tmp_path, reply="WAIT")
    assert rig.pilot.look(_card()) == "wait"
    assert rig.sent == []


def test_only_kuhy_marks_needs_you_until_the_session_works_again(tmp_path: Path) -> None:
    _run(tmp_path, "needs")
    rig = Rig(tmp_path, reply="KUHY: plug the Pixel in")
    assert rig.pilot.look(_card()) == "kuhy"
    assert rig.record()["kuhy"] == "plug the Pixel in"
    rig.now += 7 * 3600
    assert rig.pilot.look(_card()) == "waits on kuhy"
    st = store.load(tmp_path / CARD)
    assert st is not None
    st.extra[TERM]["kind"] = "working"
    store.save(tmp_path / CARD, st)
    assert rig.pilot.look(_card()) == "working"
    assert not rig.record()["kuhy"]


def _over_the_cap(root: Path) -> Rig:
    """A resting session on 2027-01-04 01:00:01, day 2 of its week, with 50 % used where 38 % may be."""
    _run(root, "finished")
    rig = Rig(root)
    rig.now = hold.AUTO_FROM + 1.0
    hold.observe(root, 0.5, hold.AUTO_FROM + 5.5 * hold.DAY, rig.now)
    return rig


def test_over_the_days_cap_the_overseer_waits_and_the_card_says_until_when(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """kuhy, 2026-12-24: "yes enforce it after january 4"."""
    rig = _over_the_cap(tmp_path)
    rig.now -= 2.0  # the holiday push still runs
    assert rig.pilot.look(_card()) == "sent"
    rig.now += 700.0  # its first wait is over, and so is the push
    assert [rig.pilot.look(_card()), rig.pilot.look(_card())] == ["over the cap"] * 2
    assert len(rig.sent) == len(rig.briefs) == 1  # no Opus call either
    lifts = hold.until(tmp_path, rig.now)
    assert lifts is not None and rig.record()["cap"] == lifts
    st = store.load(tmp_path / CARD)
    assert st is not None
    monkeypatch.setattr(card_view.time, "time", lambda: rig.now)
    assert "the day's usage cap is reached" in card_view._overseen(st)
    rig.now = lifts + 1.0  # day 3 allows 57 %
    assert "cap" not in card_view._overseen(st)
    assert rig.pilot.look(_card()) == "sent"
    assert "cap" not in rig.record()


def test_over_the_days_cap_a_session_on_the_free_credits_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = _over_the_cap(tmp_path)
    monkeypatch.setattr(autopilot.route, "choose", lambda _root, _now: route.Choice(route.CREDITS))
    assert rig.pilot.look(_card()) == "over the cap"  # its claude runs on the plan
    (tmp_path / CARD / runon.REPL).touch()
    assert rig.pilot.look(_card()) == "sent"


def _turn(rig: Rig, kind: str, *, wrote: float) -> None:
    """The session is `kind` now and last wrote at `wrote`; the overseer's record stays."""
    keep = store.load(rig.root / CARD)
    assert keep is not None
    _run(rig.root, kind, age=NOW - wrote, extra={autorun.KEY: autorun.record(keep.extra)})


def test_a_long_turn_over_the_cap_is_asked_to_end_then_stopped_and_goes_on_later(tmp_path: Path) -> None:
    """kuhy, 2026-12-24, on "one long turn can still run past the cap": "how to fix thos limits"."""
    rig = _over_the_cap(tmp_path)
    _turn(rig, "working", wrote=rig.now)
    assert rig.pilot.look(_card()) == "asked to stop"
    assert "end your turn now" in rig.sent[0][1]
    rig.now += autopilot.HALT - 1.0
    assert rig.pilot.look(_card()) == "wraps up" and rig.halted == []
    rig.now += 1.0
    _turn(rig, "working", wrote=rig.now)
    assert rig.pilot.look(_card()) == "stopped" and rig.halted == [CARD]
    rig.now += 600.0  # an Escape leaves no end of turn in the transcript: the kind stays working
    assert rig.pilot.look(_card()) == "over the cap"
    lifts = hold.until(tmp_path, rig.now)
    assert lifts is not None
    rig.now = lifts + 1.0
    assert rig.pilot.look(_card()) == "sent"
    assert not rig.record().get("halted") and len(rig.sent) == 2


def test_a_turn_kuhy_starts_over_the_cap_is_never_stopped(tmp_path: Path) -> None:
    rig = _over_the_cap(tmp_path)
    _turn(rig, "working", wrote=rig.now)
    assert rig.pilot.look(_card()) == "asked to stop"
    rig.now += 400.0
    _turn(rig, "finished", wrote=rig.now - 300.0)  # it ended its turn as asked
    assert rig.pilot.look(_card()) == "over the cap"
    rig.now += 5000.0
    _turn(rig, "working", wrote=rig.now)  # kuhy typed something
    assert rig.pilot.look(_card()) == "working"
    assert len(rig.sent) == 1 and rig.halted == []


def test_no_open_box_closes_the_note(tmp_path: Path) -> None:
    _run(tmp_path, "finished")
    rig = Rig(tmp_path)
    assert rig.pilot.look(_card(EMPTY)) == "closed"
    rig.close_ok = False
    assert rig.pilot.look(_card(EMPTY)) == "a box opened"
    assert rig.sent == []


def test_tick_skips_other_notes(tmp_path: Path) -> None:
    _run(tmp_path, "finished")
    rig = Rig(tmp_path)
    rig.pilot._cards = lambda: [_card(OPEN.replace("Automatic: all\n", ""))]
    rig.pilot.tick()
    assert rig.sent == [] and rig.briefs == []


class _View(ItemView):
    def __init__(self, body: str) -> None:  # no client: get_task returns this body, read "fresh"
        self.body, self.closed = body, []

    def get_task(self, card: str) -> CardTask:
        return _card(self.body, card)

    def close_task(self, card: str, evidence: str) -> None:
        self.closed.append((card, evidence))


class _Backend:
    def __init__(self, view: _View) -> None:
        self.done: list[str] = []
        self.pokes = 0
        backend = self

        class Sched:
            client = view

            def done_manually(self, card: str, **_: Any) -> None:
                backend.done.append(card)

        class Cache:
            def poke(self) -> None:
                backend.pokes += 1

        self.scheduler, self.cache = Sched(), Cache()


def test_close_empty_reads_the_note_fresh() -> None:
    view = _View(OPEN)  # a ticket filed since the cached snapshot
    backend = _Backend(view)
    assert not dropping.close_empty(backend, CARD)  # type: ignore[arg-type]
    assert (view.closed, backend.done, backend.pokes) == ([], [], 1)
    view.body = EMPTY
    assert dropping.close_empty(backend, CARD)  # type: ignore[arg-type]
    assert view.closed == [(CARD, dropping.OVERSEER)] and backend.done == [CARD]
