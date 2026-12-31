"""The allowlist is the contract's, write kinds land on POST routes, guard 2 agrees with the schema."""

import json
from pathlib import Path
from typing import Any

import pytest
from contract_lib import validate
from jsonschema import ValidationError
from relayfakes import DEV, req
from test_parity import bodies
from todoimpl.http import archive, asks, merge, newtask, partedit, sessions, settings
from todoimpl.http.routes import ACTION_PATH
from todoimpl.relay import envelope, kinds

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"
CARD = "abcd1234-0"
POST_ROUTES = (ACTION_PATH, asks.POST_PATH, merge.POST_PATH, sessions.POST_PATH, partedit.PATH)


def schema_kinds() -> set[str]:
    schema = json.loads((CONTRACTS / "relay-request.schema.json").read_text(encoding="utf-8"))
    return set(schema["$defs"]["kind"]["enum"])


def test_the_allowlist_is_the_contracts() -> None:
    assert set(kinds.ALL) == schema_kinds()
    assert len(kinds.ALL) == len(set(kinds.ALL)) == 50


def test_lanes() -> None:
    assert kinds.lane_of("task_go") == "act"
    assert kinds.lane_of("session_delete") == "act"
    assert kinds.lane_of("task_detail") == "read"
    assert kinds.lane_of("snapshot_refresh") == "read"


@pytest.mark.parametrize("kind", sorted(k for k, v in kinds.ROUTED.items() if v.lane == "act"))
def test_each_write_kind_posts_to_a_real_route(kind: str) -> None:
    call = kinds.ROUTED[kind].call(bodies(CARD)[kind])
    assert call.method == "POST"
    assert call.target in {newtask.PATH, archive.SET_PATH, settings.PATH, settings.OVERRIDE_PATH} or any(r.fullmatch(call.target) for r in POST_ROUTES)


def test_a_card_is_asked_for_with_or_without_its_diff() -> None:
    call = kinds.ROUTED["task_detail"].call
    assert call({"card": CARD}).target == f"/api/task/{CARD}"
    assert call({"card": CARD, "diff": False}).target == f"/api/task/{CARD}?diff=0"


def test_tokens_and_logs_keep_their_parts_in_place() -> None:
    assert (
        kinds.ROUTED["tokens"].call({"path": "/panel", "query": "days=7"}).target
        == "/api/tokens/panel?days=7"
    )
    assert kinds.ROUTED["tokens"].call({"path": "", "query": ""}).target == "/api/tokens"
    log = kinds.ROUTED["umbrella_log"].call({"card": CARD, "log": "a?b#c"}).target
    assert log == f"/api/umbrella/{CARD}/log/a%3Fb%23c"


def schema_ok(request: dict[str, Any]) -> bool:
    try:
        validate("relay-request", request)
    except ValidationError:
        return False
    return True


SID = "11111111-2222-4333-8444-555555555555"
VALID_ARGS: dict[str, dict[str, Any]] = {
    "session_mark": {"args": {"id": SID, "mark": "done"}},
    "session_delete": {"args": {"ids": [SID]}},
    "session_handoff": {"args": {"ids": [SID], "repos": {SID: "kuhyx/demo"}}},
    "session_send": {"args": {"id": SID, "text": "now say ping", "images": [{"upload": "a" * 32}]}},
    "session_new": {"args": {"repo": "kuhyx/demo", "model": "claude-opus-5-5", "text": "pong"}},
    "session_stop": {"args": {"id": SID}},
    "session_answer": {"args": {"id": SID, "ask": "a1", "allow": False}},
}
SKIP = {"new_task", "session_resume"}  # their args need more than this test builds; the route checks them
GOOD = [req(k, VALID_ARGS.get(k, b)) for k, b in bodies(CARD).items() if k not in SKIP]
GOOD += [req("snapshot_refresh", {})]
BAD = [
    req("task_start", {"args": {}}),
    req("task_start", {"card": "nope", "args": {}}),
    req("task_go", {"card": CARD, "args": {}}, dev="pc"),
    req("task_go", {"card": CARD, "args": {}}, extra=True),
    req("task_go", {"card": CARD, "args": {}}, sent_at=-1),
    req("task_detail", {"card": CARD, "extra": 1}),
    req("task_detail", {"card": CARD, "diff": True}),
    req("task_issues", {"card": CARD, "diff": False}),
    req("merge_merge", {"group": "0123456789ab", "args": {"extra": 1}}),
    req("tokens", {"path": "/../etc", "query": ""}),
    req("task_shot", {"card": CARD, "name": "a.jpg"}),
    req("image_get", {"folder": "..", "file": "1.jpg"}),
    req("image_get", {"folder": "a", "file": "../1.jpg"}),
    req("image_get", {"folder": "a", "file": "1.jpg", "x": 1}),
    req("notes", {}),
    req("notes", {"since": "yesterday"}),
    req("umbrella_log", {"card": CARD, "log": "a/b"}),
    req("live_watch", {"card": CARD}),  # the phone's live feed mirror is gone
    req("notify_test", {"x": 1}),
    req("session_transcript", {"id": SID, "before": 1, "after": 2}),
    req("session_transcript", {"id": "x"}),
    req("session_transcript", {"id": SID, "before": -1}),
    req("session_transcript", {"id": SID, "from": 1}),
]
GOOD += [
    req("task_detail", {"card": CARD, "diff": False}),
    req("session_transcript", {"id": SID, "before": 120}),
    req("session_transcript", {"id": SID, "after": 0}),
]


@pytest.mark.parametrize("request_", GOOD + BAD, ids=lambda r: str(r["kind"]))
def test_guard2_agrees_with_the_schema(request_: dict[str, Any]) -> None:
    assert (envelope.problem(envelope.normalized(request_)) is None) == schema_ok(request_)


def test_empty_objects_dropped_by_rtdb_read_as_empty() -> None:
    sent = {
        "kind": "task_go",
        "dev": DEV,
        "sent_at": 1,
    }  # body {"card", "args": {}} lost its args, here all of it
    assert envelope.normalized(sent)["body"] == {"args": {}}
    assert envelope.normalized({**sent, "kind": "snapshot_refresh"})["body"] == {}
    assert envelope.normalized({**sent, "body": "x"})["body"] == "x"


def test_t2041_unmark_null_dropped_by_rtdb_reads_as_null() -> None:
    """The app's sealer prunes nulls like RTDB, so an unmark ({mark: null}) arrives without `mark`."""
    sid = "0123abcd-0000-4000-8000-000000000001"
    sent = {"kind": "session_mark", "dev": DEV, "sent_at": 1, "body": {"args": {"ids": [sid]}}}
    assert envelope.normalized(sent)["body"] == {"args": {"ids": [sid], "mark": None}}
    assert envelope.problem(envelope.normalized(sent)) is None
    done = {**sent, "body": {"args": {"id": sid, "mark": "done"}}}
    assert envelope.normalized(done)["body"] == {"args": {"id": sid, "mark": "done"}}
