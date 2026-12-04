"""The one-pass state reader (`state._fast`) builds exactly what the strict field-by-field reader builds."""

import json
import random
from pathlib import Path
from typing import Any

import pytest
from todoimpl.board import state
from todoimpl.board.parse import StateError
from todoimpl.board.state import RunState

FIXTURE = Path(__file__).parent.parent / "fixtures" / "state.json"
BASE: dict[str, Any] = {"task_id": "abcd1234-0", "stage": "plan", "assignee": "claude"}
ODD_VALUES: list[Any] = [None, True, False, 0, 1, 2.5, "x", "plan", "Q", [], [1], {}, {"a": 1}, 10**30]


def strict(data: object) -> RunState:
    """from_dict with the fast pass off: the reference."""
    saved = state._fast
    state._fast = lambda _cls, _data: None
    try:
        return RunState.from_dict(data)
    finally:
        state._fast = saved


def outcome(read: Any, data: object) -> tuple[str, Any]:
    try:
        run = read(data)
    except StateError as exc:
        return "error", str(exc)
    return "ok", (run, [type(getattr(run, f)) for f in RunState.__dataclass_fields__])


def same_as_strict(data: object) -> None:
    assert outcome(RunState.from_dict, data) == outcome(strict, data)


def test_the_fixture_takes_the_fast_pass_and_reads_the_same() -> None:
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert state._fast(RunState, raw) is not None
    same_as_strict(raw)


@pytest.mark.parametrize("key", [*state._FAST, "extra", "verdict"])
@pytest.mark.parametrize("value", ODD_VALUES, ids=repr)
def test_any_value_of_any_field_reads_as_the_strict_reader_reads_it(key: str, value: Any) -> None:
    same_as_strict({**BASE, key: value})


@pytest.mark.parametrize("missing", ["task_id", "stage", "assignee"])
def test_a_missing_required_field_is_the_strict_error(missing: str) -> None:
    data = {k: v for k, v in BASE.items() if k != missing}
    assert state._fast(RunState, data) is None
    same_as_strict(data)


@pytest.mark.parametrize(
    "questions",
    [[{"id": "Q1", "title": "t"}], [{"id": "Q1"}], ["text"], [{"id": "Q1", "title": "t", "bogus": 1}]],
)
def test_spec_questions_good_and_bad(questions: list[Any]) -> None:
    same_as_strict({**BASE, "spec_questions": questions})


def test_a_long_note_body_is_clipped_and_extra_keys_keep_their_order() -> None:
    data = {"zeta": 1, **BASE, "note_body": "x" * (state.NOTE_BODY_MAX + 5), "alpha": {"b": 2}}
    run = RunState.from_dict(data)
    assert run.note_body is not None
    assert len(run.note_body) == state.NOTE_BODY_MAX
    assert list(run.extra) == ["zeta", "alpha"]
    same_as_strict(data)


def test_lists_are_copies_and_numbers_floats_as_before() -> None:
    stages = [{"stage": "plan"}]
    run = RunState.from_dict({**BASE, "stages": stages, "cost_usd": 2, "updated": True, "started_at": 3})
    assert run.stages == stages
    assert run.stages is not stages
    assert (run.cost_usd, run.updated, run.started_at) == (2.0, 1.0, 3)
    assert type(run.cost_usd) is float


@pytest.mark.parametrize("seed", range(300))
def test_random_mixes_read_as_the_strict_reader_reads_them(seed: int) -> None:
    rng = random.Random(seed)  # noqa: S311 - test data
    data: dict[str, Any] = dict(BASE)
    for key in rng.sample([*state._FAST, "extra", "free"], rng.randrange(1, 8)):
        data[key] = rng.choice(ODD_VALUES)
    same_as_strict(data)
    same_as_strict(json.loads(json.dumps(data)))
