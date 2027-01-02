import json
from pathlib import Path

import pytest
from runnerfakes import Env
from todoimpl.runner import policy


def write(world: Env, data: object) -> Path:
    path = world.tmp / "session-policy.json"
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


@pytest.fixture(autouse=True)
def _policy_path(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TODOIMPL_POLICY", str(world.tmp / "session-policy.json"))


def test_t1644_an_unreadable_policy_is_ignored_with_a_warning(world: Env) -> None:
    (world.tmp / "session-policy.json").mkdir()
    assert "ignored" in (policy.load().warning or "")
