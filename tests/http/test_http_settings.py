"""POST /api/settings/credits-fallback: the usual CSRF and Origin gate, a strict body, the contract answer."""

from typing import Any

import pytest
from contract_lib import validate
from httpfakes import Live, call


def post_setting(live: Live, body: Any, **hdr: str) -> Any:
    headers = {k: v for k, v in {**live.post_headers(), **hdr}.items() if v != "-"}
    return call(live.port, "POST", "/api/settings/credits-fallback", body, headers)


@pytest.mark.parametrize("enabled", [True, False])
def test_t1855_toggle_stores_the_setting_and_answers_the_credits_object(live: Live, enabled: bool) -> None:
    r = post_setting(live, {"enabled": enabled})
    assert r.status == 200, r.body
    body = r.json()
    validate("response", body)
    assert body["ok"] is True
    assert body["credits"]["enabled"] is enabled
    assert live.backend.calls == [("set_credits_fallback", str(enabled))]
    validate("requests", {"enabled": enabled}, "credits_fallback")


@pytest.mark.parametrize(
    "hdr",
    [
        {"Origin": "https://evil.example"},
        {"Origin": "-"},
        {"X-Todoimpl-Token": "wrong"},
        {"X-Todoimpl-Token": "-"},
    ],
)
def test_t1855_toggle_needs_origin_and_token(live: Live, hdr: dict[str, str]) -> None:
    r = post_setting(live, {"enabled": False}, **hdr)
    assert r.status == 403
    assert live.backend.calls == []


@pytest.mark.parametrize("body", [{}, {"enabled": "yes"}, {"enabled": True, "x": 1}, "[true]", "nope"])
def test_toggle_refuses_a_bad_body(live: Live, body: Any) -> None:
    r = post_setting(live, body)
    assert r.status == 400
    validate("response", r.json())
    assert live.backend.calls == []


def test_toggle_refuses_an_empty_body(live: Live) -> None:
    r = call(live.port, "POST", "/api/settings/credits-fallback", None, live.post_headers())
    assert r.status == 400


OVERRIDE = "/api/settings/run-override"


def test_4789e9db_the_temporary_default_is_stored_and_answered(live: Live) -> None:
    body = {"model": "claude-opus-5-6", "effort": "default", "hours": 4}
    r = call(live.port, "POST", OVERRIDE, body, live.post_headers())
    assert r.status == 200, r.body
    validate("response", r.json())
    validate("requests", body, "run_override")
    assert live.backend.calls == [("set_run_override", "claude-opus-5-6 default 4")]


def test_4789e9db_no_hours_means_no_end(live: Live) -> None:
    body = {"model": "default", "effort": "low"}  # what the phone sends: RTDB keeps no null
    assert call(live.port, "POST", OVERRIDE, body, live.post_headers()).status == 200
    assert live.backend.calls == [("set_run_override", "default low None")]


@pytest.mark.parametrize(
    "change", [{"model": "gpt-5"}, {"effort": "huge"}, {"hours": 0}, {"hours": "4"}, {"hours": True}, {"x": 1}]
)
def test_4789e9db_a_bad_temporary_default_is_refused(live: Live, change: dict[str, Any]) -> None:
    body = {"model": "default", "effort": "low", "hours": None, **change}
    r = call(live.port, "POST", OVERRIDE, body, live.post_headers())
    assert r.status == 400
    assert live.backend.calls == []


def test_4789e9db_the_temporary_default_needs_origin_and_token(live: Live) -> None:
    headers = {**live.post_headers(), "Origin": "https://evil.example"}
    body = {"model": "default", "effort": "low", "hours": None}
    assert call(live.port, "POST", OVERRIDE, body, headers).status == 403
