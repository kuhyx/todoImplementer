"""T2636: reconnect an expired OmniRoute provider (kilo-gateway) from the board, not the dashboard.

kuhy (2026-11-29): "todo implementer should have a way of connecting and using omni route so I can do it".
kilo-gateway's login expired and the only fix was the OmniRoute dashboard. `gateway.connect` lists every
connection, takes a new API key, runs the gateway's own test and starts the health unit after a green one.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from gatewayfakes import GOOD_KEY, MASKED, NOW, Gateway, connection
from todoimpl.gateway import connect
from todoimpl.gateway.client import Client, GatewayError

KILO = "id-kilo-gateway"


@pytest.fixture
def kilo(gateway: Gateway, monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Add an expired API-key kilo-gateway and an OAuth row; record the health unit starts."""
    conns = gateway.answers["/api/providers"]["connections"]
    conns.append(
        connection(
            "kilo-gateway", authType="apikey", testStatus="expired", lastError="Token expired, sign in again"
        )
    )
    conns.append(connection("claude-oauth", authType="oauth"))
    started: list[list[str]] = []
    monkeypatch.setattr(connect.subprocess, "run", lambda argv, **_kw: started.append(argv))
    return started


def row(listing: dict[str, Any], conn_id: str) -> dict[str, Any]:
    return next(r for r in listing["connections"] if r["id"] == conn_id)


def test_t2636_the_listing_puts_failing_rows_first_and_carries_no_key(
    gateway: Gateway, kilo: list[list[str]]
) -> None:
    got = connect.listing(Client(), NOW)
    states = [r["state"] for r in got["connections"]]
    assert states == sorted(states, key=["failing", "off", "cooling", "ok"].index)
    assert row(got, KILO) | {"tested": None} == {
        "id": KILO, "provider": "kilo-gateway", "name": "kilo-gateway", "auth": "apikey", "state": "failing",
        "status": "expired", "until": None, "error": "Token expired, sign in again", "tested": None,
        "keyPage": "https://app.kilo.ai/profile", "signIn": True,
    }  # fmt: skip
    assert row(got, "id-claude-oauth")["auth"] == "oauth"
    assert row(got, "id-nvidia")["error"] == ""
    assert got["dashboard"] == gateway.url + "/dashboard/providers"
    assert MASKED not in json.dumps(got)
    assert "apiKey" not in json.dumps(got)
    assert kilo == []


def test_t2636_a_good_key_reconnects_and_starts_the_health_unit(
    gateway: Gateway, kilo: list[list[str]]
) -> None:
    got = connect.set_key(Client(), KILO, f"  {GOOD_KEY}\n", NOW)
    assert gateway.keys == {KILO: GOOD_KEY}
    assert (got["state"], got["status"], got["error"]) == ("ok", "active", "")
    assert got["tested"] is not None
    assert [argv[-1] for argv in kilo] == [connect.HEALTH_UNIT]
    assert "--no-block" in kilo[0]


def test_t2636_a_refused_key_stays_failing_and_syncs_nothing(gateway: Gateway, kilo: list[list[str]]) -> None:
    got = connect.set_key(Client(), KILO, "stale-key", NOW)
    assert gateway.keys == {KILO: "stale-key"}
    assert (got["state"], got["status"]) == ("failing", "expired")
    assert "sign in again" in got["error"]
    assert kilo == []


def test_t2636_a_red_test_that_answers_500_still_returns_the_row(
    gateway: Gateway, kilo: list[list[str]]
) -> None:
    gateway.test_fails = True
    got = connect.retest(Client(), KILO, NOW)
    assert got["state"] == "failing"


def test_t2636_a_retest_of_a_green_row_syncs_the_combo(gateway: Gateway, kilo: list[list[str]]) -> None:
    assert connect.retest(Client(), "id-nvidia", NOW)["state"] == "ok"
    assert len(kilo) == 1


@pytest.mark.parametrize(
    ("conn_id", "key", "why"),
    [
        (KILO, "", "one line"),
        (KILO, "two words", "one line"),
        (KILO, "x" * (connect.MAX_KEY + 1), "one line"),
        ("id-claude-oauth", GOOD_KEY, "OAuth"),
        ("id-nobody", GOOD_KEY, "no such connection"),
        ("../etc", GOOD_KEY, "no such connection"),
    ],
)
def test_t2636_a_refused_request_changes_nothing(
    gateway: Gateway, kilo: list[list[str]], conn_id: str, key: str, why: str
) -> None:
    with pytest.raises(connect.ConnectError, match=why):
        connect.set_key(Client(), conn_id, key, NOW)
    assert gateway.keys == {}
    assert kilo == []


def test_t2636_a_key_the_gateway_rejects_is_a_connect_error_without_the_key(
    gateway: Gateway, kilo: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    real = Client.admin

    def refuse_put(self: Client, path: str, body: object = None, method: str | None = None) -> Any:
        if method == "PUT":
            msg = "HTTP 400"
            raise GatewayError(msg)
        return real(self, path, body, method)

    monkeypatch.setattr(Client, "admin", refuse_put)
    with pytest.raises(connect.ConnectError, match="did not take the key") as caught:
        connect.set_key(Client(), KILO, GOOD_KEY, NOW)
    assert GOOD_KEY not in str(caught.value)


def test_t2636_a_missing_systemctl_does_not_fail_the_reconnect(
    gateway: Gateway, kilo: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_tool(*_a: object, **_kw: object) -> None:
        raise OSError("no systemctl")

    monkeypatch.setattr(connect.subprocess, "run", no_tool)
    assert connect.set_key(Client(), KILO, GOOD_KEY, NOW)["state"] == "ok"


def test_t2636_a_listing_without_connections_is_empty(gateway: Gateway) -> None:
    gateway.answers["/api/providers"] = {"error": "odd"}
    assert connect.listing(Client(), NOW)["connections"] == []
