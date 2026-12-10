"""`scripts/stall_report.py`: the stall log by signature and guard, and the stream gap behind a model wait (2026-12-04).

The measuring round of the 40 perf parts: which signatures a shipped guard already closed (no episode after its
time) and which still come back, read from `stalls.jsonl` and the cards' streams. Read-only.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
from todoimpl.stall import program, tally

REPO = Path(__file__).resolve().parents[2]
RUN = "/home/kuhy/.cache/todoImplementer"
T0 = datetime(2026, 11, 27, 20, 0, tzinfo=UTC).timestamp()


def _iso(at: float) -> str:
    return datetime.fromtimestamp(at, UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _log(root: Path, rows: list[dict[str, object]]) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "stalls.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return root / "stalls.jsonl"


def _stream(root: Path, card: str, stamps: list[tuple[str, float]]) -> None:
    (root / card).mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"type": kind, "timestamp": _iso(at), "message": {}}) for kind, at in stamps]
    (root / card / "implement-1.stream.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _episode(sig: str, since: float, card: str = "aaaaaaaa-0", idle: int = 65) -> dict[str, object]:
    return {"at": since + idle, "card": card, "detail": "d", "idle": idle, "signature": sig, "since": since}


def test_episodes_skip_the_end_lines(tmp_path: Path) -> None:
    log = _log(
        tmp_path,
        [_episode("stall-model", T0), {"at": T0 + 90, "card": "aaaaaaaa-0", "ended": T0 + 90, "since": T0}],
    )
    assert [e.signature for e in tally.episodes(log)] == ["stall-model"]
    assert tally.episodes(tmp_path / "none.jsonl") == []


def test_a_job_signature_counts_the_episodes_after_each_guard(tmp_path: Path) -> None:
    wait_shims = next(at for name, at, _ in tally.GUARDS if name == "wait-shims")
    rows = tally.episodes(
        _log(
            tmp_path,
            [_episode("stall-job-tail", wait_shims - 600), _episode("stall-job-tail", wait_shims + 600)],
        )
    )
    [(sig, count, per)] = tally.table(rows)
    assert (sig, count, per["wait-shims"]) == ("stall-job-tail", 2, 1)
    assert "stall-clock-fixes" not in per  # a guard only counts for the signatures it closes


def test_a_model_wait_is_matched_to_the_stream_gap_that_made_it(tmp_path: Path) -> None:
    _stream(
        tmp_path,
        "aaaaaaaa-0",
        [("user", T0), ("assistant", T0 + 5), ("user", T0 + 300), ("assistant", T0 + 301)],
    )
    log = _log(tmp_path, [_episode("stall-model", T0 + 5, idle=70)])
    [ep] = tally.episodes(log)
    assert tally.stream_gap(tmp_path / "aaaaaaaa-0", ep) == pytest.approx(295, abs=1)
    assert tally.longest(tmp_path / "aaaaaaaa-0") == pytest.approx(295, abs=1)
    assert tally.longest(tmp_path / "aaaaaaaa-0", since=T0 + 100) == pytest.approx(1, abs=1)
    assert "gap 295 s" in tally.render([ep], tmp_path)


def test_the_report_script_prints_the_table_and_a_cards_longest_gap(tmp_path: Path) -> None:
    _stream(tmp_path, "aaaaaaaa-0", [("user", T0), ("assistant", T0 + 42)])
    _log(tmp_path, [_episode("stall-model", T0, idle=60), _episode("stall-job-sed", T0)])
    script = str(REPO / "scripts" / "stall_report.py")
    out = subprocess.run(
        [sys.executable, script, "--root", str(tmp_path)], capture_output=True, text=True, check=True
    ).stdout
    assert "stall-model" in out
    assert "stall-job-sed" in out
    assert "gap 42 s" in out
    one = subprocess.run(
        [sys.executable, script, "--root", str(tmp_path), "--longest", "aaaaaaaa-0"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert float(one.stdout) == pytest.approx(42, abs=1)


@pytest.mark.parametrize(
    ("script", "word"),
    [
        ("sed -i 's/a/b/' $(ls tests/*.py)", "sed"),
        (f"cd {RUN}/f3c4d316-0/children/f3c4d316-1/wt && make fast", "make"),
        ('export PATH="${PATH//:\\/x\\/.venv\\/bin/}"; scripts/test.sh --shard 1/10', "test.sh"),
        (f"{RUN}/ba5c3ff1-0/scratch/shs.sh 4", "script"),
        ("while systemctl --user is-active -q u; do inotifywait -t 30 x; done", "systemctl"),
        ("for s in 6; do make -s test-shard SHARD=$s; done", "make"),
        ("time (make -s test-shard SHARD=3)", "make"),
        ("s=$(date +%s); make -s test-shard SHARD=1 SHARDS=2", "make"),
        ("SKIP=pytest timeout 58 ~/.claude/scripts/capped.sh pre-commit run --all-files", "pre-commit"),
        ("systemd-run --user --collect --slice=todoimpl.slice --wait --quiet -- make x", "make"),
        (f"L={RUN}/d3142f69-0/logs/gd_full.log; godot --headless x", "godot"),
        ("PYTHONPATH=/x/server /x/.venv/bin/python -m todoimpl.thing", "python"),
    ],
)
def test_t2658_every_recorded_wait_names_its_real_program(script: str, word: str) -> None:
    """The wrapper-named signatures of 2026-11-20/21 (`job-cd`, `job-export`, `job-unknown`, ...) name the program."""
    assert program.name(script) == word
