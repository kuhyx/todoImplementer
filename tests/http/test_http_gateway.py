"""T2636: the OmniRoute reconnect panel's API: the contract answers, the POST gate, a strict body."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from contract_lib import validate
from httpfakes import Live, call

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gateway"))

from gatewayfakes import API_KEY, GOOD_KEY, MASKED, NOW, PASSWORD, Gateway, connection, world
from todoimpl.gateway import connect

KILO = "/api/gateway/connections/id-kilo-gateway"


@pytest.fixture
def omni(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Gateway]:
    """Serve a fake gateway with an expired API-key kilo-gateway; starting the health unit does nothing."""
    where = tmp_path / "omniroute"
    where.mkdir()
    (where / "api_key").write_text(API_KEY, encoding="utf-8")
    (where / "admin_password").write_text(PASSWORD, encoding="utf-8")
    monkeypatch.setenv("TODOIMPL_OMNIROUTE_DIR", str(where))
    fake = Gateway(world(NOW))
    fake.answers["/api/providers"]["connections"].append(
        connection("kilo-gateway", authType="apikey", testStatus="expired", lastError="sign in again")
    )
    monkeypatch.setenv("TODOIMPL_FREE_GATEWAY", fake.url)
    monkeypatch.setattr(connect.subprocess, "run", lambda *_a, **_kw: None)
    yield fake
    fake.stop()


def post(live: Live, path: str, body: Any, **hdr: str) -> Any:
    headers = {k: v for k, v in {**live.post_headers(), **hdr}.items() if v != "-"}
    return call(live.port, "POST", path, body, headers)


def test_the_listing_matches_the_contract_and_hides_every_key(live: Live, omni: Gateway) -> None:
    r = call(live.port, "GET", "/api/gateway/connections")
    assert r.status == 200, r.body
    validate("gateway", r.json())
    assert r.json()["connections"][0]["state"] == "failing"
    assert MASKED.encode() not in r.body


def test_a_new_key_reconnects_kilo(live: Live, omni: Gateway) -> None:
    validate("gateway", {"key": GOOD_KEY}, "key_body")
    r = post(live, f"{KILO}/key", {"key": GOOD_KEY})
    assert r.status == 200, r.body
    validate("gateway", r.json(), "result")
    assert r.json()["connection"]["state"] == "ok"
    assert GOOD_KEY.encode() not in r.body


def test_a_retest_answers_the_fresh_row(live: Live, omni: Gateway) -> None:
    validate("gateway", {}, "test_body")
    r = post(live, f"{KILO}/test", {})
    assert r.status == 200, r.body
    validate("gateway", r.json(), "result")
    assert r.json()["connection"]["status"] == "expired"


@pytest.mark.parametrize("hdr", [{"Origin": "https://evil.example"}, {"X-Todoimpl-Token": "-"}])
def test_a_post_needs_origin_and_token(live: Live, omni: Gateway, hdr: dict[str, str]) -> None:
    assert post(live, f"{KILO}/key", {"key": GOOD_KEY}, **hdr).status == 403
    assert omni.keys == {}


@pytest.mark.parametrize(
    ("verb", "body"),
    [
        ("key", {}),
        ("key", {"key": 7}),
        ("key", {"key": "a", "x": 1}),
        ("test", {"key": "a"}),
        ("key", "nope"),
    ],
)
def test_a_bad_body_is_refused(live: Live, omni: Gateway, verb: str, body: Any) -> None:
    r = post(live, f"{KILO}/{verb}", body)
    assert r.status == 400
    assert r.json()["error"]["code"] == "bad_request"
    assert omni.keys == {}


def test_an_unknown_connection_is_a_bad_request(live: Live, omni: Gateway) -> None:
    r = post(live, "/api/gateway/connections/id-nobody/test", {})
    assert r.status == 400
    assert "no such connection" in r.json()["error"]["message"]


def test_a_gateway_that_is_down_is_upstream_unavailable(live: Live, omni: Gateway) -> None:
    omni.stop()
    assert (
        call(live.port, "GET", "/api/gateway/connections").json()["error"]["code"] == "upstream_unavailable"
    )
    r = post(live, f"{KILO}/test", {})
    assert (r.status, r.json()["error"]["code"]) == (502, "upstream_unavailable")
