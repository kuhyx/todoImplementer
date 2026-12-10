"""Credits off for an empty balance go back on by themselves once a 1-token probe pays (kuhy, 2026-12-10).

A fake transport stands in for api.anthropic.com: no network. `root` is the ready credits root (conftest).
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from todoimpl.credits import errors, revive, route, setting

if TYPE_CHECKING:
    from pathlib import Path

NOW = 1_800_000_000.0
LOW = '{"type":"error","error":{"type":"invalid_request_error","message":"Your credit balance is too low"}}'


class FakeApi:
    """The messages endpoint: answers `status`/`text` (or raises `error`) and records every call."""

    def __init__(self, status: int = 200, text: str = "{}", error: OSError | None = None) -> None:
        self.reply, self.error = (status, text), error
        self.calls: list[tuple[str, str, dict[str, str], dict[str, object]]] = []

    def __call__(
        self, method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float
    ) -> tuple[int, str]:
        assert body is not None
        assert timeout > 0
        self.calls.append((method, url, headers, json.loads(body)))
        if self.error is not None:
            raise self.error
        return self.reply


def _tripped() -> None:
    setting.turn_off(errors.BALANCE_REASON, NOW - 3600)


def test_balance_back_turns_the_credits_on(root: Path) -> None:
    _tripped()
    assert route.state_of(root, NOW)[0] == "off"
    api = FakeApi()
    assert revive.check(api) == revive.REVIVED
    assert setting.enabled()
    assert setting.off() is None
    assert route.state_of(root, NOW)[0] == "ready"
    method, url, headers, body = api.calls[0]
    assert (method, url) == ("POST", revive.URL)
    assert headers["x-api-key"].startswith("sk-ant-")
    assert body["max_tokens"] == 1
    assert "haiku" in str(body["model"])


def test_balance_still_low_keeps_them_off(root: Path) -> None:
    _tripped()
    assert revive.check(FakeApi(400, LOW)) == revive.STILL_LOW
    assert setting.off() == (errors.BALANCE_REASON, NOW - 3600)
    assert not setting.enabled()


@pytest.mark.parametrize(
    "api",
    [
        FakeApi(500, "overloaded"),
        FakeApi(401, '{"error":{"type":"authentication_error"}}'),
        FakeApi(error=OSError()),
    ],
)
def test_no_verdict_keeps_them_off(root: Path, api: FakeApi) -> None:
    _tripped()
    assert revive.check(api) == revive.UNKNOWN
    assert not setting.enabled()


def test_kuhys_own_toggle_off_is_never_probed(root: Path) -> None:
    setting.set_enabled(value=False)
    api = FakeApi()
    assert revive.check(api) == revive.SKIPPED
    assert api.calls == []
    assert not setting.enabled()


def test_another_reason_and_credits_on_are_never_probed(root: Path) -> None:
    api = FakeApi()
    assert revive.check(api) == revive.SKIPPED  # on: nothing to do
    setting.turn_off("something else", NOW)
    assert revive.check(api) == revive.SKIPPED
    assert api.calls == []


def test_purchased_balance_is_never_probed(root: Path) -> None:
    _tripped()
    data = json.loads(setting.settings_path().read_text())
    setting.settings_path().write_text(json.dumps({**data, setting.PURCHASED_KEY: 5}))
    api = FakeApi()
    assert revive.check(api) == revive.SKIPPED
    assert api.calls == []


def test_no_key_is_never_probed(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _tripped()
    monkeypatch.setenv("TODOIMPL_APIKEY", str(root / "absent"))
    api = FakeApi()
    assert revive.check(api) == revive.SKIPPED
    assert api.calls == []


def test_a_toggle_during_the_probe_wins(root: Path) -> None:
    _tripped()

    def kuhy_turns_it_off(*args: object) -> tuple[int, str]:
        setting.set_enabled(value=False)
        return FakeApi()(*args)  # type: ignore[arg-type]

    assert revive.check(kuhy_turns_it_off) == revive.SKIPPED
    assert not setting.enabled()


def test_a_newer_switch_off_is_not_undone(root: Path) -> None:
    assert not setting.revive(errors.BALANCE_REASON, NOW)
    setting.turn_off(errors.BALANCE_REASON, NOW + 5)
    assert not setting.revive(errors.BALANCE_REASON, NOW)
    assert setting.revive(errors.BALANCE_REASON, NOW + 5)


def test_the_loop_never_raises(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(_transport: object = None) -> str:
        raise RuntimeError

    monkeypatch.setattr(revive, "check", boom)
    assert revive.CreditRevive().tick() == revive.UNKNOWN
