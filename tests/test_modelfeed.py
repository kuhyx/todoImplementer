"""The newest model of each family comes off the Anthropic models list (kuhy 2026-12-22: "always newest")."""

import json
from pathlib import Path

import pytest
from todoimpl import modelfeed, modelpick
from todoimpl.apikey import store

KEY = "sk-ant-api03-" + "x" * 40
LISTED = [
    {"id": "claude-opus-5-7", "created_at": "2027-01-10T00:00:00Z"},
    {"id": "claude-opus-5-6", "created_at": "2026-12-21T00:00:00Z"},
    {"id": "claude-sonnet-5-6", "created_at": "2026-12-21T00:00:00Z"},
    {"id": "claude-haiku-6-0", "created_at": "2027-01-11T00:00:00Z"},
    {"id": "claude-haiku-4-5-20251001", "created_at": "2025-10-01T00:00:00Z"},
    {"id": "claude-3-5-sonnet-20241022", "created_at": "2024-10-22T00:00:00Z"},
]


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("TODOIMPL_HOME", str(tmp_path))
    return tmp_path


def _reply(models: list[dict[str, str]], code: int = 200) -> modelfeed.Transport:
    def transport(url: str, headers: dict[str, str], timeout: float) -> tuple[int, str]:
        assert url.startswith(modelfeed.MODELS_URL)
        assert headers["x-api-key"] == KEY
        del timeout
        return code, json.dumps({"data": models})

    return transport


def test_with_no_list_yet_the_builtin_ids_stand(root: Path) -> None:
    assert modelfeed.newest_all(root) == dict(zip(modelfeed.FAMILIES, modelfeed.BUILTIN, strict=True))


def test_a_fetched_list_names_the_newest_of_each_family(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store, "read_key", lambda: KEY)
    assert modelfeed.refresh(root, _reply(LISTED), now=1000.0)
    newest = modelfeed.newest_all(root)
    assert newest == {"fable": "claude-fable-5-2", "opus": "claude-opus-5-7", "sonnet": "claude-sonnet-5-6",
                      "haiku": "claude-haiku-6-0"}  # fmt: skip
    # the picker, the default and an old pin follow it
    assert [c["id"] for c in modelpick.choices()] == list(newest.values())
    assert modelpick.label("claude-opus-5-7") == "Opus 5.7"
    assert modelpick.resolve("claude-opus-5-5") == "claude-opus-5-7"
    assert modelfeed.upgrade("claude-haiku-5-5", root) == "claude-haiku-6-0"
    assert modelfeed.upgrade("opus", root) == "opus"  # an alias: the CLI picks
    # a launch's --model names the newest id, an alias too (kuhy: always the newest, not the CLI's own alias)
    assert [modelfeed.cli(m, root) for m in ("sonnet", "opus", "claude-haiku-5-5", "gpt-oss-120b")] == [
        "claude-sonnet-5-6", "claude-opus-5-7", "claude-haiku-6-0", "gpt-oss-120b"]  # fmt: skip


def test_a_stale_list_never_goes_below_the_builtin_ids(root: Path) -> None:
    old = [{"id": "claude-opus-4-1", "created_at": ""}, {"id": "claude-sonnet-5-5", "created_at": ""}]
    modelfeed.path(root).write_text(json.dumps({"fetched": 1.0, "models": old}), encoding="utf-8")
    assert modelfeed.newest("opus", root) == "claude-opus-5-6"
    assert modelfeed.newest("sonnet", root) == "claude-sonnet-5-6"


def test_a_failed_fetch_keeps_the_last_good_list(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store, "read_key", lambda: KEY)
    assert modelfeed.refresh(root, _reply(LISTED), now=1000.0)
    assert not modelfeed.refresh(root, _reply([], code=500), now=2000.0)
    assert not modelfeed.refresh(root, _reply([]), now=2000.0)  # an empty list is no news

    def offline(url: str, headers: dict[str, str], timeout: float) -> tuple[int, str]:
        raise OSError(url, headers, timeout)

    assert not modelfeed.refresh(root, offline, now=2000.0)
    assert modelfeed.newest("opus", root) == "claude-opus-5-7"
    assert modelfeed.age(root, now=2000.0) == 1000.0


def test_no_key_fetches_nothing(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store, "read_key", lambda: None)

    def never(url: str, headers: dict[str, str], timeout: float) -> tuple[int, str]:
        raise AssertionError((url, headers, timeout))

    assert not modelfeed.refresh(root, never)
    assert modelfeed.tick(root, never, now=5.0) == modelfeed.RETRY_S


def test_the_feed_refreshes_only_a_list_older_than_its_ttl(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store, "read_key", lambda: KEY)
    assert modelfeed.tick(root, _reply(LISTED), now=1000.0) == modelfeed.TTL_S
    calls: list[str] = []

    def counted(url: str, headers: dict[str, str], timeout: float) -> tuple[int, str]:
        calls.append(url)
        return _reply(LISTED)(url, headers, timeout)

    assert modelfeed.tick(root, counted, now=1000.0 + 60) == modelfeed.TTL_S - 60
    assert calls == []
    modelfeed.tick(root, counted, now=1000.0 + modelfeed.TTL_S)
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("model_id", "parsed"),
    [
        ("claude-opus-5-6", ("opus", (5, 6))),
        ("claude-opus-4-20250514", ("opus", (4, 0))),
        ("claude-haiku-4-5-20251001", ("haiku", (4, 5))),
        ("claude-3-5-sonnet-20241022", None),
        ("gpt-5", None),
        ("opus", None),
    ],
)
def test_ids_parse_to_family_and_version(model_id: str, parsed: tuple[str, tuple[int, int]] | None) -> None:
    assert modelfeed.parse(model_id) == parsed
