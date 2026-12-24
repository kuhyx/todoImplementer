"""A patch between two JSON values turns the old one into exactly the new one; the app has the same cases."""

import copy
import json
import random
from pathlib import Path
from typing import Any

import pytest
from todoimpl.relay.treediff import apply, diff

CASES = json.loads(
    (Path(__file__).parent.parent.parent / "contracts" / "treediff-cases.json").read_text(encoding="utf-8")
)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_the_shared_cases(case: dict[str, Any]) -> None:
    patch = diff(case["old"], case["new"])
    assert json.dumps(patch) == json.dumps(case["patch"])
    assert json.dumps(apply(case["old"], patch)) == json.dumps(case["new"])


def value(rng: random.Random, depth: int = 0) -> Any:
    kind = rng.randrange(3 if depth > 2 else 6)
    if kind == 0:
        return rng.choice([True, False, None, 0, 1, 1.5, 2])
    if kind < 3:
        return rng.choice(["", "a", "b", "ż"])
    if kind == 3:
        return {rng.choice("abcd"): value(rng, depth + 1) for _ in range(rng.randrange(4))}
    if kind == 4:
        return [value(rng, depth + 1) for _ in range(rng.randrange(4))]
    return [{"id": rng.randrange(6), "v": value(rng, depth + 1)} for _ in range(rng.randrange(6))]


def test_any_two_values() -> None:
    rng = random.Random(7)  # noqa: S311 - test data
    for _ in range(4000):
        old, new = value(rng), value(rng)
        kept = copy.deepcopy(old)
        patch = json.loads(json.dumps(diff(old, new)))
        assert json.dumps(apply(old, patch)) == json.dumps(new)
        assert json.dumps(old) == json.dumps(kept)


@pytest.mark.parametrize("patch", [[2, [[0, 5]]], [2, [[7, 1]]], [9, 1]])
def test_a_patch_that_does_not_fit_is_an_error(patch: list[Any]) -> None:
    with pytest.raises((ValueError, IndexError)):
        apply(["a"], patch)
