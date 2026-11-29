"""T2640: the `/gateway` panel signs OpenRouter in by itself, the way it signs Kilo in (T2639).

kuhy (2026-11-29): "OpenRouter has a similar login the board could run ... can you build that?" OpenRouter's
sign-in is PKCE: the board sends the browser to openrouter.ai with a code challenge, kuhy approves there, and
the browser comes back to the board's own callback with a code. The board swaps that code (with the verifier
only it holds) for a new key, saves it and tests it. The board tab's next check then answers done.
"""

from __future__ import annotations

import json
import time
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from contract_lib import validate
from gatewayfakes import GOOD_KEY, NOW, Gateway, connection
from todoimpl.gateway import connect, pkce, signin
from todoimpl.gateway.client import Client
from todoimpl.http import gateway as http_gateway
from todoimpl.http import getroutes
from todoimpl.http.auth import PUBLIC_ORIGIN

OR = "id-openrouter"
PC = "http://127.0.0.1:8786"


# `landing` reads the real clock, so a test that goes through the callback starts its sign-in on it too.


class OpenRouter:
    """A scripted OpenRouter key exchange: one answer per POST, every call kept."""

    def __init__(self) -> None:
        self.answers: list[tuple[int, Any]] = [(200, {"key": GOOD_KEY, "user_id": "u-1"})]
        self.calls: list[tuple[str, object]] = []

    def __call__(self, url: str, body: object = None) -> tuple[int, Any]:
        self.calls.append((url, body))
        assert url == pkce.EXCHANGE
        return self.answers.pop(0)


@pytest.fixture
def openrouter(gateway: Gateway, monkeypatch: pytest.MonkeyPatch) -> OpenRouter:
    """Give an expired API-key OpenRouter row, a scripted exchange, no health unit, no sign-in left."""
    conns = gateway.answers["/api/providers"]["connections"]
    conns[:] = [c for c in conns if c["provider"] != "openrouter"]
    conns.append(connection("openrouter", authType="apikey", testStatus="expired", lastError="bad key"))
    monkeypatch.setattr(connect.subprocess, "run", lambda *_a, **_kw: None)
    fake = OpenRouter()
    monkeypatch.setattr(signin, "_call", fake)
    monkeypatch.setattr(signin, "_pending", {})
    monkeypatch.setattr(signin, "_ended", {})
    return fake


def link(started: dict[str, Any]) -> dict[str, str]:
    """Return the sign-in link's query, one value per name."""
    parts = urlsplit(started["url"])
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == pkce.AUTH
    return {k: v[0] for k, v in parse_qs(parts.query).items()}


def test_t2640_the_openrouter_row_offers_the_sign_in(gateway: Gateway, openrouter: OpenRouter) -> None:
    rows = {r["id"]: r for r in connect.listing(Client(), NOW)["connections"]}
    assert rows[OR]["signIn"] is True


def test_t2640_the_link_carries_the_challenge_and_comes_back_here(
    gateway: Gateway, openrouter: OpenRouter
) -> None:
    started = signin.start(Client(), OR, NOW, PC)
    assert (started["state"], started["code"], started["expires"]) == ("waiting", "", NOW + 600)
    query = link(started)
    assert query["callback_url"] == "http://localhost:8786" + pkce.CALLBACK_PATH
    assert query["code_challenge_method"] == "S256"
    assert query["key_label"] == "todoImplementer"
    pending = signin._pending[OR]
    assert query["code_challenge"] == pkce.challenge(pending.verifier) != pending.verifier
    assert query["state"] == pending.nonce
    assert pending.verifier not in json.dumps(started)
    assert openrouter.calls == []  # nothing to ask OpenRouter before kuhy approves
    assert signin.check(Client(), OR, NOW + 3)["state"] == "waiting"
    phone = link(signin.start(Client(), OR, NOW, PUBLIC_ORIGIN))
    assert phone["callback_url"] == PUBLIC_ORIGIN + pkce.CALLBACK_PATH


def test_t2640_the_rfc_7636_challenge() -> None:
    assert (
        pkce.challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk")
        == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    )


@pytest.mark.parametrize(
    "back", ["", "https://evil.example", "http://127.0.0.1:8786/x", "http://10.0.0.2:8786"]
)
def test_t2640_a_sign_in_only_comes_back_to_this_board(
    gateway: Gateway, openrouter: OpenRouter, back: str
) -> None:
    with pytest.raises(connect.ConnectError, match="only come back to this board"):
        signin.start(Client(), OR, NOW, back)
    assert signin._pending == {}


def test_t2640_the_callback_saves_the_key_and_the_check_says_done(
    gateway: Gateway, openrouter: OpenRouter
) -> None:
    query = link(signin.start(Client(), OR, time.time(), PC))
    verifier = signin._pending[OR].verifier
    reply = http_gateway.landing(urlencode({"code": "or-code-1", "state": query["state"]}))
    assert (reply.status, dict(reply.headers)["Location"]) == (303, "/gateway")
    assert openrouter.calls == [
        (pkce.EXCHANGE, {"code": "or-code-1", "code_verifier": verifier, "code_challenge_method": "S256"})
    ]
    assert gateway.keys == {OR: GOOD_KEY}
    done = signin.check(Client(), OR, time.time())
    assert (done["state"], done["connection"]["id"], done["connection"]["state"]) == ("done", OR, "ok")
    assert GOOD_KEY not in json.dumps(done)
    assert signin.check(Client(), OR, time.time())["state"] == "none"
    again = http_gateway.landing(urlencode({"code": "or-code-1", "state": query["state"]}))
    assert again.status == 400  # a used sign-in cannot be replayed
    assert len(openrouter.calls) == 1


@pytest.mark.parametrize(
    ("query", "why"),
    [
        ({}, b"no sign-in code"),
        ({"code": "c"}, b"no sign-in code"),
        ({"code": "c", "state": "forged"}, b"not the board's current one"),
    ],
)
def test_t2640_a_callback_without_the_boards_state_saves_nothing(
    gateway: Gateway, openrouter: OpenRouter, query: dict[str, str], why: bytes
) -> None:
    signin.start(Client(), OR, time.time(), PC)
    reply = http_gateway.landing(urlencode(query))
    assert reply.status == 400
    assert why in reply.body
    assert (openrouter.calls, gateway.keys) == ([], {})
    assert signin.check(Client(), OR, time.time())["state"] == "waiting"


@pytest.mark.parametrize(
    ("answer", "why"), [((403, None), "HTTP 403"), ((0, None), "unreachable"), ((200, {}), "HTTP 200")]
)
def test_t2640_a_refused_exchange_ends_the_sign_in(
    gateway: Gateway, openrouter: OpenRouter, answer: tuple[int, Any], why: str
) -> None:
    openrouter.answers = [answer]
    query = link(signin.start(Client(), OR, time.time(), PC))
    reply = http_gateway.landing(urlencode({"code": "c", "state": query["state"]}))
    assert reply.status == 400
    got = signin.check(Client(), OR, time.time())
    assert (got["state"], got["connection"]) == ("denied", None)
    assert why in got["message"]
    assert gateway.keys == {}


def test_t2640_a_late_callback_expires(gateway: Gateway, openrouter: OpenRouter) -> None:
    query = link(signin.start(Client(), OR, NOW, PC))
    assert signin.land(Client(), query["state"], "c", NOW + 601)["state"] == "expired"
    assert openrouter.calls == []


def test_t2640_the_http_routes(gateway: Gateway, openrouter: OpenRouter) -> None:
    def post(verb: str, raw: bytes) -> tuple[int, Any]:
        found = http_gateway.POST_PATH.fullmatch(f"/api/gateway/connections/{OR}/{verb}")
        assert found is not None
        reply = http_gateway.handle_post(found, raw)
        return reply.status, json.loads(reply.body)

    status, body = post("signin", json.dumps({"back": PC}).encode())
    assert (status, body["signin"]["state"]) == (200, "waiting")
    validate("gateway", body, "signin_result")
    assert post("signin", b'{"back": 1}')[0] == 400
    assert post("signin", b'{"back": "x", "y": 1}')[0] == 400
    assert post("check", json.dumps({"back": PC}).encode())[0] == 400  # back belongs to signin only
    nonce = link(body["signin"])["state"]
    handler = getroutes.route(pkce.CALLBACK_PATH, None, urlencode({"code": "c", "state": nonce}))  # type: ignore[arg-type]
    assert handler is not None
    assert handler().status == 303
    status, body = post("check", b"{}")
    assert (status, body["signin"]["state"]) == (200, "done")
    validate("gateway", body, "signin_result")
