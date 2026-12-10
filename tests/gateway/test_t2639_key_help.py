"""T2639: the `/gateway` panel says where each key comes from, and signs kilo-gateway in by itself.

kuhy (2026-11-29): "this does not tell me where to get the key from... I want full E2E GUI interface with ALL
STEPS that CAN be done automatically". Every row now carries the page where its provider makes keys. A provider
with a device-code sign-in (kilo-gateway) gets one from the board: the board starts it, kuhy approves it on
Kilo's page, and the board saves the token as the key and tests it, with nothing to copy or paste.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from contract_lib import validate
from gatewayfakes import GOOD_KEY, NOW, Gateway, connection
from todoimpl.gateway import connect, keypages, signin
from todoimpl.gateway.client import Client
from todoimpl.http import gateway as http_gateway

KILO = "id-kilo-gateway"
START = keypages.DEVICE["kilo-gateway"]
CODE = "poll-code-1"
APPROVE = "https://app.kilo.ai/device-auth?code=AB12-CD34"


class Kilo:
    """A scripted Kilo device-auth API: the start answer, then one poll answer per check."""

    def __init__(self) -> None:
        self.start: tuple[int, Any] = (
            200, {"code": CODE, "user_code": "AB12-CD34", "verificationUrl": APPROVE, "expiresIn": 599},
        )  # fmt: skip
        self.polls: list[tuple[int, Any]] = []
        self.calls: list[tuple[str, object]] = []

    def __call__(self, url: str, body: object = None) -> tuple[int, Any]:
        self.calls.append((url, body))
        if url == START:
            return self.start
        assert url == f"{START}/{CODE}"
        return self.polls.pop(0) if self.polls else (202, None)


@pytest.fixture
def kilo(gateway: Gateway, monkeypatch: pytest.MonkeyPatch) -> Kilo:
    """An expired API-key kilo-gateway, an OAuth row, a scripted Kilo, no health unit and no sign-in left over."""
    conns = gateway.answers["/api/providers"]["connections"]
    conns.append(
        connection("kilo-gateway", authType="apikey", testStatus="expired", lastError="sign in again")
    )
    conns.append(connection("claude-oauth", authType="oauth"))
    monkeypatch.setattr(connect.subprocess, "run", lambda *_a, **_kw: None)
    fake = Kilo()
    monkeypatch.setattr(signin, "_call", fake)
    monkeypatch.setattr(signin, "_pending", {})
    return fake


def rows(gateway: Gateway) -> dict[str, dict[str, Any]]:
    return {r["id"]: r for r in connect.listing(Client(), NOW)["connections"]}


def test_t2639_every_row_links_where_its_key_is_made(gateway: Gateway, kilo: Kilo) -> None:
    got = rows(gateway)
    assert got[KILO]["keyPage"] == "https://app.kilo.ai/profile"
    assert got["id-groq"]["keyPage"] == "https://console.groq.com/keys"
    assert got["id-claude-oauth"]["keyPage"] == "https://duckduckgo.com/?q=claude-oauth+API+key"
    assert all(r["keyPage"].startswith("https://") for r in got.values())
    assert [i for i, r in got.items() if r["signIn"]] == [KILO]  # an OAuth row never signs in here


def test_t2639_an_approved_sign_in_saves_the_token_as_the_key(gateway: Gateway, kilo: Kilo) -> None:
    started = signin.start(Client(), KILO, NOW)
    assert started == {
        "state": "waiting", "url": APPROVE, "code": "AB12-CD34", "expires": NOW + 599, "message": "",
        "connection": None,
    }  # fmt: skip
    assert kilo.calls == [(START, {})]
    assert signin.check(Client(), KILO, NOW + 3)["state"] == "waiting"
    assert gateway.keys == {}
    kilo.polls.append((200, {"status": "approved", "token": GOOD_KEY, "userEmail": "k@example.com"}))
    done = signin.check(Client(), KILO, NOW + 6)
    assert done["state"] == "done"
    assert gateway.keys == {KILO: GOOD_KEY}
    assert (done["connection"]["id"], done["connection"]["state"]) == (KILO, "ok")
    assert GOOD_KEY not in json.dumps(done)
    assert signin.check(Client(), KILO, NOW + 9)["state"] == "none"  # it is over: nothing left to ask about


@pytest.mark.parametrize(
    ("poll", "state"), [((403, None), "denied"), ((410, None), "expired")]
)  # fmt: skip
def test_t2639_a_denied_or_expired_code_ends_the_sign_in(
    gateway: Gateway, kilo: Kilo, poll: tuple[int, Any], state: str
) -> None:
    signin.start(Client(), KILO, NOW)
    kilo.polls.append(poll)
    got = signin.check(Client(), KILO, NOW + 3)
    assert (got["state"], got["url"], got["connection"]) == (state, "", None)
    assert got["message"]
    assert gateway.keys == {}
    assert signin.check(Client(), KILO, NOW + 6)["state"] == "none"


def test_t2639_a_code_past_its_life_expires_without_asking(gateway: Gateway, kilo: Kilo) -> None:
    signin.start(Client(), KILO, NOW)
    assert signin.check(Client(), KILO, NOW + 600)["state"] == "expired"
    assert len(kilo.calls) == 1


def test_t2639_a_hiccup_keeps_waiting(gateway: Gateway, kilo: Kilo) -> None:
    signin.start(Client(), KILO, NOW)
    kilo.polls += [(0, None), (500, None), (200, {"status": "pending"})]
    assert [signin.check(Client(), KILO, NOW + i)["state"] for i in (1, 2, 3)] == ["waiting"] * 3


@pytest.mark.parametrize(
    ("conn_id", "answer", "why"),
    [
        ("id-groq", None, "cannot sign this provider in"),
        ("id-claude-oauth", None, "cannot sign this provider in"),
        ("id-nobody", None, "no such connection"),
        (KILO, (500, None), "HTTP 500"),
        (KILO, (0, None), "unreachable"),
        (KILO, (200, {"code": CODE, "verificationUrl": "http://evil.example/x"}), "unexpected sign-in link"),
        (KILO, (200, {"nope": 1}), "did not start"),
    ],
)
def test_t2639_a_sign_in_that_cannot_start_is_a_connect_error(
    gateway: Gateway, kilo: Kilo, conn_id: str, answer: tuple[int, Any] | None, why: str
) -> None:
    if answer is not None:
        kilo.start = answer
    with pytest.raises(connect.ConnectError, match=why):
        signin.start(Client(), conn_id, NOW)
    assert signin._pending == {}


def test_t2639_the_http_verbs_answer_the_sign_in(gateway: Gateway, kilo: Kilo) -> None:
    def post(verb: str, raw: bytes = b"{}") -> tuple[int, Any]:
        found = http_gateway.POST_PATH.fullmatch(f"/api/gateway/connections/{KILO}/{verb}")
        assert found is not None
        reply = http_gateway.handle_post(found, raw)
        return reply.status, json.loads(reply.body)

    status, body = post("signin")
    assert (status, body["ok"], body["signin"]["state"], body["signin"]["url"]) == (
        200,
        True,
        "waiting",
        APPROVE,
    )
    validate("gateway", body, "signin_result")
    kilo.polls.append((200, {"status": "approved", "token": GOOD_KEY}))
    status, body = post("check")
    assert (status, body["signin"]["state"], body["signin"]["connection"]["state"]) == (200, "done", "ok")
    validate("gateway", body, "signin_result")
    validate("gateway", post("check")[1], "signin_result")  # state none
    assert post("check", b'{"x": 1}')[0] == 400
