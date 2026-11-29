"""T2638: a login the gateway saw dead reads failing on the board, whatever OmniRoute's own test says.

Live (2026-11-29): OmniRoute's credential test marked a logged-out kilo-gateway "active" every few minutes,
so the `/gateway` panel showed it "ok" while every request through it answered 401. The gateway's health
tick (~/src/utils omniroute_offload) now remembers such a login in `dead_logins.json` until a real request
through it answers; the panel and the top bar's provider counts read that record.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from gatewayfakes import GOOD_KEY, NOW, Gateway, connection
from todoimpl.gateway import connect, snapshot
from todoimpl.gateway.client import Client

if TYPE_CHECKING:
    from pathlib import Path

KILO = "id-kilo-gateway"


@pytest.fixture
def dead(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    where = tmp_path / "gw-state"
    where.mkdir()
    (where / snapshot.DEAD_FILE).write_text(json.dumps({"kilo-gateway": "2026-11-29T13:04:07+00:00"}))
    monkeypatch.setenv("TODOIMPL_OMNIROUTE_STATE", str(where))
    return where


@pytest.fixture
def kilo(gateway: Gateway, monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """kilo-gateway as OmniRoute shows it after its own test revived it: active, no error."""
    gateway.answers["/api/providers"]["connections"].append(connection("kilo-gateway", authType="apikey"))
    started: list[list[str]] = []
    monkeypatch.setattr(connect.subprocess, "run", lambda argv, **_kw: started.append(argv))
    return started


def test_t2638_the_panel_shows_a_remembered_dead_login_failing(
    gateway: Gateway, kilo: list[list[str]], dead: Path
) -> None:
    got = connect.listing(Client(), NOW)
    first = got["connections"][0]
    assert (first["id"], first["state"], first["status"]) == (KILO, "failing", "active")
    assert first["error"] == snapshot.DEAD_WHY


def test_t2638_without_the_record_omniroutes_word_stands() -> None:
    conns = [connection("kilo-gateway"), connection("nvidia")]
    body = snapshot.build({"providers": {"connections": conns}}, NOW)
    assert body["counts"]["failing"] == 0
    assert snapshot.dead_logins() == frozenset()


def test_t2638_with_the_record_the_top_bar_counts_it_failing(dead: Path) -> None:
    conns = [connection("kilo-gateway"), connection("nvidia")]
    body = snapshot.build({"providers": {"connections": conns}}, NOW)
    assert {p["id"]: p["state"] for p in body["providers"]} == {"kilo-gateway": "failing", "nvidia": "ok"}
    assert body["counts"]["failing"] == 1


def test_t2638_a_new_key_still_syncs_and_says_the_real_request_decides(
    gateway: Gateway, kilo: list[list[str]], dead: Path
) -> None:
    got = connect.set_key(Client(), KILO, GOOD_KEY, NOW)
    assert [argv[-1] for argv in kilo] == [connect.HEALTH_UNIT]
    assert (got["state"], got["error"]) == ("failing", connect.CHECKING)


def test_t2638_a_record_that_does_not_parse_is_no_record(dead: Path) -> None:
    (dead / snapshot.DEAD_FILE).write_text("{nope")
    assert snapshot.dead_logins() == frozenset()
