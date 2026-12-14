"""A model that works is not a stall; a turn that is hung, or a watch that was asleep, is judged right (stall-model).

Ticket 00088843: `stall-model` came back 95 times. A model that streams (thinking, text, tool arguments) writes
partial lines, each one real activity. A card in a tmux terminal has no `turn.pid`, so the watch never sees it
(term/status.py judges it from its transcript). A watch that did not run (the machine slept) must not blame the
model for the time it was blind: card c96b7ce5-0 was filed "quiet 27946 s: waiting on the model" on the morning
after a night's suspend.
"""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING, Any

from todoimpl.runner import orphans
from todoimpl.stall import report, scan
from todoimpl.stall.watch import LIMIT, StallWatch

if TYPE_CHECKING:
    from pathlib import Path

CARD = "587cf325-0"
T0 = 1_795_200_000.0
STEM = f"implement-{T0 - 600:.3f}"
DELTA = {"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "thinking_delta"}}}


class Clock:
    def __init__(self, now: float) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def _turn(root: Path) -> Path:
    run_dir = root / CARD
    run_dir.mkdir(parents=True)
    orphans.begin(run_dir, STEM, "implement", None)
    orphans.write(run_dir, pid=os.getpid(), start=orphans.start_of(os.getpid()))
    return run_dir


def _activity(run_dir: Path, at: float) -> None:
    row = {"type": "activity", "at": at, "kind": "tool", "text": "x", "tool": None}
    (run_dir / scan.EVENTS).write_text(json.dumps(row) + "\n", encoding="utf-8")


def _delta(run_dir: Path, at: float) -> None:
    """The model streams one more delta at `at`: claude appends a line, so the file's mtime is `at`."""
    stream = run_dir / f"{STEM}.stream.jsonl"
    with stream.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(DELTA) + "\n")
    os.utime(stream, (at, at))


def _watch(root: Path, clock: Clock) -> StallWatch:
    return StallWatch(root, clock=clock, diagnose=lambda _run: ("stall-model", "no command runs: waiting on the model"))


def _filed() -> list[dict[str, Any]]:
    return json.loads(report.path().read_text("utf-8"))["errors"] if report.path().exists() else []


def test_a_model_streaming_for_over_a_minute_is_not_filed_and_a_silent_one_is(tmp_path: Path) -> None:
    run_dir = _turn(tmp_path)
    _activity(run_dir, T0)
    clock = Clock(T0)
    watch = _watch(tmp_path, clock)
    for second in range(0, 91, 5):  # 90 s of thinking deltas after the last tool result: no stall
        clock.now = T0 + second
        _delta(run_dir, clock.now)
        watch.tick()
    assert _filed() == []
    clock.now = T0 + 90 + LIMIT - 1  # the stream went quiet 59 s ago: still inside the rule
    watch.tick()
    assert _filed() == []
    clock.now = T0 + 90 + LIMIT + 2  # 62 s of nothing from a live turn: a hung model is filed, once
    watch.tick()
    watch.tick()
    (record,) = _filed()
    assert (record["signature"], record["count"]) == ("stall-model", 1)


def test_a_card_in_a_terminal_has_no_turn_and_is_never_watched(tmp_path: Path) -> None:
    run_dir = tmp_path / CARD
    run_dir.mkdir()
    (run_dir / "term.json").write_text(json.dumps({"session_id": "s", "transcript": "t"}), encoding="utf-8")
    _activity(run_dir, T0 - 5000)
    assert scan.running(tmp_path) == []
    _watch(tmp_path, Clock(T0)).tick()
    assert _filed() == []


def test_a_watch_that_was_asleep_does_not_blame_the_model(tmp_path: Path) -> None:
    run_dir = _turn(tmp_path)
    _activity(run_dir, T0)
    clock = Clock(T0 + 30)
    watch = _watch(tmp_path, clock)
    watch.tick()
    clock.now = T0 + 27946  # the machine slept all night; the first tick after it sees a huge quiet
    watch.tick()
    assert _filed() == []
    clock.now += LIMIT - 1  # the card still gets its minute of watched time
    watch.tick()
    assert _filed() == []
    clock.now += 2  # a minute of watched silence after waking: a stall, counted from the wake-up
    watch.tick()
    (record,) = _filed()
    assert record["count"] == 1
    assert "quiet 6" in record["detail"]
