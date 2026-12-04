"""T2651: an automatic ticket Haiku failed reruns once more on Haiku, then once on Sonnet (kuhy, 2026-12-04).

Live (e5f5267e-0): Haiku children failed red-gate tickets and sat `failed` for kuhy. kuhy: "Implement all 5":
the fifth is a fallback: Haiku fails twice on an automatic ticket -> escalate once to Sonnet. A deploy that
failed (the phone away) is not the model's and stays; a Sonnet failure stays for kuhy, so there is no loop.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.board import state as store
from todoimpl.repotask import ticketmodel
from todoimpl.runner import haikurescue, retry
from todoimpl.umbrella import revive

if TYPE_CHECKING:
    from pathlib import Path

LIVE = "The live check still saw criteria not done: C1"
PHONE = "pushed, not deployed: deploy failed (exit 1): deploy: phone 23181JEGR08034 unreachable"
NOW = 1_800_000_000.0


def _failed(error: str = LIVE, stage: str = "live_check", **extra: object) -> store.RunState:
    st = store.RunState(task_id="umbr0004-1", stage="failed", repo="kuhyx/wiki-kb", error=error)
    st.extra.update(
        failed_stage=stage, ticket_model=ticketmodel.HAIKU, live_fixes=1, zero_done_retry=1, **extra
    )
    return st


def _item() -> object:
    return type("Item", (), {"repo": "kuhyx/wiki-kb", "parts": [], "body": "kuhy's own text"})()


def test_t2651_the_first_haiku_failure_reruns_on_haiku_with_a_fresh_budget(tmp_path: Path) -> None:
    st = _failed()
    assert revive.revive(st, tmp_path, NOW) is True
    assert (st.stage, st.resume_at, st.error) == (retry.PAUSED, NOW, None)
    assert st.extra["resume_stage"] == "live_check"
    assert st.extra[haikurescue.FAILS] == 1
    assert not haikurescue.escalated(st)
    assert "live_fixes" not in st.extra
    assert "zero_done_retry" not in st.extra  # the fresh-session retry comes back too (e5f5267e-6 lacked it)


def test_t2651_the_second_haiku_failure_runs_on_sonnet_and_stays_there(tmp_path: Path) -> None:
    st = _failed(**{haikurescue.FAILS: 1})
    assert revive.sonnet_again(st, tmp_path, NOW) is True
    assert haikurescue.escalated(st)
    ticketmodel.mark(st, _item(), None)  # type: ignore[arg-type]
    assert ticketmodel.of(st) == haikurescue.SONNET


def test_t2651_a_sonnet_failure_stays_for_kuhy(tmp_path: Path) -> None:
    st = _failed(**{haikurescue.FAILS: 2, haikurescue.SONNET_KEY: 1})
    st.extra[ticketmodel.KEY] = haikurescue.SONNET
    assert revive.sonnet_again(st, tmp_path, NOW) is False
    assert (st.stage, st.error) == ("failed", LIVE)


def test_t2651_a_failed_deploy_and_a_non_haiku_run_stay(tmp_path: Path) -> None:
    deploy = _failed(PHONE, stage="shipping")
    assert revive.sonnet_again(deploy, tmp_path, NOW) is False
    kuhys = _failed()
    kuhys.extra.pop(ticketmodel.KEY)
    assert revive.sonnet_again(kuhys, tmp_path, NOW) is False
    assert kuhys.stage == "failed"


def test_t2651_the_constants_match_ticketmodel() -> None:
    assert haikurescue.HAIKU == ticketmodel.HAIKU
    assert haikurescue.TICKET_KEY == ticketmodel.KEY
