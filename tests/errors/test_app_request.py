"""An app change a user asked for from inside the app (`request.app`, tutor 4X9F) is its own ticket."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from todoimpl.errors import adapters, ticket

if TYPE_CHECKING:
    from pathlib import Path

# What tutor's `tutor/app_change.py` writes to `tutor-requests.json`, one record.
TUTOR_RECORD = {
    "app": "tutor-requests",
    "repo": "kuhyx/tutor",
    "signature": "app-3f9c0a1b2c4d",
    "kind": "request.app",
    "message": "Show the mnemonic above the front, before the answer is revealed",
    "top_frame": None,
    "count": 1,
    "first_seen": "2026-12-15T18:32:53+00:00",
    "last_seen": "2026-12-15T18:32:53+00:00",
    "build": 0,
    "version_name": None,
    "detail": 'The learner asked, verbatim: "I ignore the mnemonic, show it first". Why (the tutor): -. '
    "Session 20261215-192726-eddf, card mail/dkim-what.",
    "open": True,
}


def _read(tmp_path: Path) -> ticket.AppError:  # type: ignore[name-defined]
    path = tmp_path / "tutor-requests.json"
    path.write_text(json.dumps({"version": 1, "errors": [TUTOR_RECORD]}), encoding="utf-8")
    [found] = adapters.contract(path)
    return found


def test_tutor_record_parses_as_a_contract_record(tmp_path: Path) -> None:
    found = _read(tmp_path)
    assert found.kind == ticket.REQUEST
    assert found.repo == "kuhyx/tutor"
    assert found.key == "tutor-requests:app-3f9c0a1b2c4d"


def test_a_request_ticket_asks_to_build_not_to_fix(tmp_path: Path) -> None:
    found = _read(tmp_path)
    assert ticket.title(found).startswith("Build tutor-requests: request.app Show the mnemonic")
    lines = ticket.body(found).splitlines()
    assert lines[:2] == [ticket.REQUEST_GOAL, ticket.REQUEST_DONE]
    text = "\n".join(lines)
    assert ticket.GOAL not in text
    assert ticket.SCOPE not in text  # "fix only this error" would stop the feature
    assert "Error: request.app: Show the mnemonic above the front" in text
    assert 'verbatim: "I ignore the mnemonic, show it first"' in text
    assert text.endswith("Error-Signature: tutor-requests:app-3f9c0a1b2c4d")


def test_regoal_leaves_a_request_ticket_alone(tmp_path: Path) -> None:
    assert ticket.regoal(ticket.body(_read(tmp_path))) is None


def test_an_error_ticket_is_unchanged() -> None:
    assert ticket.REQUEST_GOAL not in ticket.body(adapters.parse({**TUTOR_RECORD, "kind": "crash"}))
