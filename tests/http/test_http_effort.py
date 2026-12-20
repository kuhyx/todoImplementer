"""POST /api/task/<id>/effort: the effort picker's click, over the page and the relay (b5c887e4-0)."""

import json

from contract_lib import CONTRACTS, validate
from httpfakes import Live, post
from todoimpl import effortpick
from todoimpl.http import bodies
from todoimpl.relay.kinds import ROUTED

DEV = "0123abcd-0000-4000-8000-00000000beef"  # an install uuid


def test_b5c887e4_the_picker_posts_a_known_level_or_default_and_nothing_else(live: Live) -> None:
    for level in effortpick.IDS:
        assert post(live, "effort", {"effort": level}).status == 200
    assert post(live, "effort", {"effort": "ultra"}).status == 400
    assert post(live, "effort", {"effort": "max", "model": "x"}).status == 400
    assert live.backend.calls == [("effort", live.backend.task_id, lv) for lv in effortpick.IDS]


def test_b5c887e4_the_relay_kind_and_the_contracts_name_the_same_levels() -> None:
    assert "task_effort" in ROUTED
    body = {"card": "abcd1234-0", "args": {"effort": "xhigh"}}
    validate("relay-request", {"kind": "task_effort", "dev": DEV, "created": 1, "sent_at": 1, "body": body})
    assert bodies.check("effort", {}) == "body must be exactly {effort}"
    schema = json.loads((CONTRACTS / "requests.schema.json").read_text(encoding="utf-8"))
    assert tuple(schema["$defs"]["effort"]["properties"]["effort"]["enum"]) == effortpick.IDS
