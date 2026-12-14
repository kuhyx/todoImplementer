"""T2523: the `(kuhy)` mark counts in every head plans write, not only `C9. (kuhy)` (card c96b7ce5).

`parse_criteria` kept `C9.` of `- C9. (kuhy) ...` in front of the mark, so the sole-approve hash never saw
it: an approval criterion written with a leading dash shipped without kuhy's approve.
"""

from __future__ import annotations

import pytest
from todoimpl.runner import crithash
from todoimpl.runner.parsing import parse_criteria

MAIL = "kuhy approves the mail in the board ask, then it is sent"
HEADS = (  # every head a plan writes or might write for criterion 2
    "C2. (kuhy)",
    "- C2. (kuhy)",
    "- C2: (kuhy)",
    "* C2) (kuhy)",
    "C2 (kuhy)",
    "**C2** (kuhy)",
    "**C2.** (kuhy)",
    "- **C2**: (kuhy)",
    "C2 [a1-0]: (kuhy)",
    "- C2 [a1-0]: (kuhy)",
    "- C2. (kuhy) [a1-0]:",
    "2. (kuhy)",
    "- (kuhy)",
)
OLD = (  # heads that already counted: the hash kuhy's stored approve carries must not move
    ("C2. (kuhy) " + MAIL, MAIL),
    ("C2 [a1-0]: (kuhy) " + MAIL, MAIL),
    ("C2. (kuhy) [a1-0]: " + MAIL, "[a1-0]: " + MAIL),
    ("2. (kuhy) " + MAIL, MAIL),
    ("- (kuhy) " + MAIL, MAIL),
    ("C2. " + MAIL, MAIL),
)


def _plan(head: str) -> str:
    return f"## Acceptance criteria\n- C1. I open the draft\n{head} {MAIL}\n## Notes\n"


@pytest.mark.parametrize("head", HEADS)
def test_t2523_every_head_marks_the_criterion_kuhys(head: str) -> None:
    plan = _plan(head)
    criteria = parse_criteria(plan)
    assert len(criteria) == 2
    assert crithash.for_ask(plan, "review") == crithash.for_ask(plan, "c2")  # the sole approve finds it
    assert (
        crithash.normalise(f"{head} {MAIL}").removeprefix("[a1-0]: ") == MAIL
    )  # a mark-first part key stays


@pytest.mark.parametrize(("line", "words"), OLD)
def test_t2523_heads_that_counted_keep_their_hash(line: str, words: str) -> None:
    assert crithash.normalise(line) == words
