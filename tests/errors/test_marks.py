"""The marks of an error run: which parts may ship by themselves and who answers no questions."""

from __future__ import annotations

from todoimpl.board.state import RunState
from todoimpl.errors import marks
from todoimpl.repotask.model import Part


def part(key: str, body: str) -> Part:
    return Part(key, key[:8], 0, f"t {key}", body, "medium", None, human=False, held=False)


def run(**extra: object) -> RunState:
    return RunState(task_id="abcd1234-0", stage="implement", extra=dict(extra))


MARK = {"app_error": {"reason": "weekly", "keys": ["a:1"]}}


def test_signatures_are_the_signature_lines_of_a_text() -> None:
    assert marks.signatures(
        "x\n  Error-Signature: a:1  \nError-Signature: b:2\nnot Error-Signature: c:3"
    ) == ["a:1", "b:2"]
    assert marks.signatures("") == []
