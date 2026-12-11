"""T2687: children that wait only for the Pixel do not put their umbrella in Needs you; a unit that could not
start goes back to work.

Live (3443110d-0, 2026-12-11): 18 of the automatic note's 38 children waited for the Pixel. kartka's,
dufs-cloud's and todo-app's deploys exit 1 ("phone 23181JEGR08034 not connected", "phone ... unreachable"),
so they never tried the emulator; the card sat in Needs you and every babysitter retry ran the kartka
children's turns again. A tutor child failed for good when systemd-run hit "Resource temporarily
unavailable" for a minute.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from todoimpl.board import state as store
from todoimpl.runner import emudeploy, phone, retry
from todoimpl.runner.checks import CheckResult
from todoimpl.umbrella import bounce, revive, revivephone

if TYPE_CHECKING:
    from pathlib import Path

NOW = 1_800_000_000.0
KARTKA = (
    "pushed, not deployed: deploy failed (exit 1): ==> git pull --ff-only in /home/kuhy/src/kartka\n"
    "deploy: phone 23181JEGR08034 not connected; nothing installed"
)
RELEASE = (
    "pushed and deployed, not on the phone: release v1.0.215 is built; the phone is unreachable (Pixel "
    "23181JEGR08034 not in adb, exit 30): it installs 1.0.215 (313) when the Pixel attaches"
)
UNIT = "could not start the turn unit todoimpl-turn-3443110d-33-implement-1797009367.825: "


@pytest.fixture
def attached(monkeypatch: pytest.MonkeyPatch) -> set[str]:
    serials: set[str] = set()
    monkeypatch.setattr(phone, "attached_serials", lambda *_a, **_k: serials)
    return serials


def _failed(error: str, stage: str = "shipping") -> store.RunState:
    st = store.RunState(task_id="umbr0003-1", stage="failed", repo="kuhyx/kartka", error=error)
    st.extra["failed_stage"] = stage
    return st


def _asks() -> store.RunState:
    st = store.RunState(task_id="umbr0003-2", stage="implement", repo="kuhyx/kartka", last_tag="A")
    st.extra["waiting_phone"] = {"checks": "open a chapter"}
    return st


def test_t2687_a_deploy_that_says_the_phone_is_away_is_a_phone_wait() -> None:
    assert bounce.phone_away(KARTKA) and bounce.phone_away(RELEASE)
    assert bounce.undeployed(_failed(KARTKA)) and bounce.undeployed(_failed(RELEASE))
    assert bounce.needs(_failed(RELEASE)).startswith("release v1.0.215 is built")
    assert not bounce.phone_away("pushed, not deployed: deploy failed (exit 1): gradle error")


def test_t2687_phone_only_children(attached: set[str]) -> None:
    del attached
    assert revive.phone_only(_failed(KARTKA)) and revive.phone_only(_failed(RELEASE))
    assert revive.phone_only(_asks())
    tried = _asks()
    tried.extra["waiting_phone"][phone.TRIED] = True
    assert not revive.phone_only(tried)  # the Pixel was there and the turn still asked: kuhy looks
    spent = _failed(KARTKA)
    spent.extra[revive.PHONE_RESHIPS] = revive.MAX_PHONE_RESHIPS
    assert not revive.phone_only(spent)
    assert not revive.phone_only(_failed("pushed, not deployed: deploy failed (exit 1): gradle error"))
    assert not revive.phone_only(_failed(UNIT, "implement"))
    assert not revive.phone_only(None)


def test_t2687_the_pixel_back_ships_and_attaches_them(tmp_path: Path, attached: set[str]) -> None:
    run_dir = tmp_path / "umbr0003-0"
    asks, release = _asks(), _failed(RELEASE)
    store.save(run_dir / "children" / "umbr0003-2", asks)
    assert revive.phone_owing(run_dir)
    assert revive.revive(asks, tmp_path, NOW) is False  # the Pixel is still away
    attached.add(phone.SERIAL)
    assert revive.revive(asks, tmp_path, NOW) is True
    assert (asks.stage, asks.last_tag, asks.extra["phone_attached"]) == ("live_check", None, True)
    assert revive.revive(release, tmp_path, NOW) is True
    assert (release.stage, release.error) == ("shipping", None)


def test_t2687_a_unit_systemd_could_not_start_goes_back_bounded(tmp_path: Path, attached: set[str]) -> None:
    del attached
    st = _failed(UNIT, "implement")
    for n in range(1, revivephone.MAX_UNIT_REVIVES + 1):
        assert revive.revive(st, tmp_path, NOW) is True
        assert (st.stage, st.extra["resume_stage"], st.extra[revivephone.UNIT_REVIVES]) == (
            retry.PAUSED,
            "implement",
            n,
        )
        st.stage, st.error, st.extra["failed_stage"] = "failed", UNIT, "implement"
    assert revive.revive(st, tmp_path, NOW) is False  # no loop on a broken systemd


def test_t2687_a_red_deploy_that_says_the_phone_is_away_tries_the_emulator(
    tmp_path: Path, attached: set[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    script = tmp_path / "emulator_run.sh"
    script.write_text("#!/bin/sh\n")
    monkeypatch.setenv("TODOIMPL_EMULATOR", str(script))
    tail = KARTKA.partition("(exit 1): ")[2]
    red = CheckResult("deploy", "scripts/deploy.sh", 1, tail, "log")
    assert emudeploy.away(red)
    assert emudeploy.away(CheckResult("deploy", "scripts/deploy.sh", 30, "x", "log"))
    assert not emudeploy.away(CheckResult("deploy", "scripts/deploy.sh", 1, "gradle error", "log"))
    attached.add(phone.SERIAL)
    assert not emudeploy.away(red)  # the Pixel is there: its own red is real
