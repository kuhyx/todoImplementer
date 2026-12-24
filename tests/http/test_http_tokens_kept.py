"""`/api/tokens` never waits on a slow build (todoimpl/http/tokens_kept.py)."""

from __future__ import annotations

import json
import threading
import time
from http import HTTPStatus
from typing import TYPE_CHECKING, Any

from todoimpl.http import tokens_kept
from todoimpl.http.tokens_kept import DEFAULTS, TokensKept

if TYPE_CHECKING:
    from pathlib import Path

    import pytest
    from todoimpl.http.reply import Reply

OVERVIEW = "/api/tokens/panel/overview"


class _Builds:
    """A handler that counts its builds and can be held or made to fail."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.gate = threading.Event()
        self.gate.set()
        self.status = HTTPStatus.OK
        self.broken = False

    def __call__(self, path: str, query: str) -> tuple[HTTPStatus, dict[str, Any]]:
        self.calls.append((path, query))
        self.gate.wait(10)
        if self.broken:
            raise RuntimeError("boom")
        return self.status, {"n": len(self.calls)}


def _body(reply: Reply) -> dict[str, Any]:
    return json.loads(reply.body)


def _stamp(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    stamp = ["1"]
    monkeypatch.setattr(tokens_kept, "store_stamp", lambda: stamp[0])
    return stamp


def _saved(store: Path, count: int) -> None:
    for _ in range(200):
        if len(list(store.glob("*.json"))) >= count:
            return
        time.sleep(0.01)


def test_a_fresh_answer_is_not_rebuilt_whatever_the_query_order(monkeypatch: pytest.MonkeyPatch) -> None:
    _stamp(monkeypatch)
    builds = _Builds()
    kept = TokensKept(builds)
    first = _body(kept.get(OVERVIEW, "a=1&b=2"))
    assert (first["n"], first["stale"]) == (1, False)
    assert _body(kept.get(OVERVIEW, "b=2&a=1")) == first
    assert len(builds.calls) == 1


def test_a_slow_rebuild_hands_out_the_old_answer_as_stale(monkeypatch: pytest.MonkeyPatch) -> None:
    stamp = _stamp(monkeypatch)
    builds = _Builds()
    kept = TokensKept(builds)
    old = _body(kept.get(OVERVIEW, ""))
    stamp[0] = "2"
    builds.gate.clear()
    began = time.monotonic()
    again = _body(kept.get(OVERVIEW, ""))
    assert time.monotonic() - began < 1
    assert (again["n"], again["as_of"], again["stale"]) == (1, old["as_of"], True)
    builds.gate.set()
    for _ in range(200):
        if not _body(kept.get(OVERVIEW, ""))["stale"]:
            break
        time.sleep(0.01)
    assert _body(kept.get(OVERVIEW, ""))["n"] == 2


def test_an_old_answer_over_an_unmoved_store_is_rebuilt(monkeypatch: pytest.MonkeyPatch) -> None:
    _stamp(monkeypatch)
    monkeypatch.setattr(tokens_kept, "FRESH_S", 0.0)
    builds = _Builds()
    kept = TokensKept(builds)
    kept.get(OVERVIEW, "")
    assert _body(kept.get(OVERVIEW, ""))["n"] == 2


def test_unfiltered_answers_survive_a_restart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _stamp(monkeypatch)
    builds = _Builds()
    kept = TokensKept(builds, tmp_path)
    kept.get(OVERVIEW, "cwd=%2Fa")  # filtered: not saved
    kept.get("/api/tokens/items", "")
    _saved(tmp_path, 1)
    assert len(list(tmp_path.glob("*.json"))) == 1
    later = _Builds()
    assert _body(TokensKept(later, tmp_path).get("/api/tokens/items", ""))["n"] == 2
    assert later.calls == []


def test_errors_are_answered_but_not_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    _stamp(monkeypatch)
    builds = _Builds()
    builds.status = HTTPStatus.SERVICE_UNAVAILABLE
    kept = TokensKept(builds)
    reply = kept.get(OVERVIEW, "")
    assert (reply.status, _body(reply)) == (503, {"n": 1})
    builds.broken = True
    assert kept.get(OVERVIEW, "").status == 500
    builds.broken, builds.status = False, HTTPStatus.OK
    assert _body(kept.get(OVERVIEW, ""))["n"] == 3


def test_drill_downs_are_always_built_anew() -> None:
    builds = _Builds()
    kept = TokensKept(builds)
    assert [_body(kept.get("/api/tokens/session/k", ""))["n"] for _ in range(2)] == [1, 2]
    assert "as_of" not in _body(kept.get("/api/tokens/session/k", ""))


def test_warm_builds_each_default_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _stamp(monkeypatch)
    builds = _Builds()
    TokensKept(builds, tmp_path).warm()
    assert len(builds.calls) == len(DEFAULTS)
    _saved(tmp_path, len(DEFAULTS))
    later = _Builds()
    TokensKept(later, tmp_path).warm()
    assert later.calls == []


def test_the_store_stamp_moves_with_the_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = tmp_path / "tokens.db"
    monkeypatch.setattr(tokens_kept.db, "store_path", lambda: str(store))
    missing = tokens_kept.store_stamp()
    store.write_text("x")
    assert tokens_kept.store_stamp() != missing
