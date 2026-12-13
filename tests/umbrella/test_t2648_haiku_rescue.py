"""T2648: a free child the free models failed reruns once on Haiku 5.5 (kuhy, 2026-12-04).

Live (04ad52f9-0, the free one-note): 11 children sat `failed` on their own work: a 404 from
xkiro/mistral-large, nemotron's context window, gates red after 5 free fix turns, a refused privacy check.
kuhy: "free child that failed on the free models -> rerun on Haiku 5.5". A pushed child whose deploy failed
(the phone away) is not the model's and stays. Since T2687 (kuhy, 2026-12-08) the rerun is on Sonnet.
"""

from __future__ import annotations

import threading
from collections import deque
from typing import TYPE_CHECKING

import pytest
from runnerfakes import Notes
from todoimpl.board import state as store
from todoimpl.errors import marks
from todoimpl.repotask import ticketmodel
from todoimpl.runner import chain, freeok, freeroute, haikurescue, phone, recovery, retry
from todoimpl.runner.phone_sched import PhoneEngine
from todoimpl.umbrella import revive
from todoimpl.umbrella.store import child_dir

if TYPE_CHECKING:
    from pathlib import Path

CARD = "umbr0003-0"
MISTRAL = "The implement turn failed: free model error: 404 xkiro/mistralai/mistral-large-2512: model"
GATE_CHECKS = "The gate is still red after 5 fix turn(s):\n1 test failed"
PRE_PUSH = "Pre-push gate step verify_review_first is red (exit 1):\nFAILED: 2 of 29"
PHONE = "pushed, not deployed: deploy failed (exit 30): deploy_owner: phone 23181JEGR08034 unreachable"
NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def _public(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(freeok, "free_text", lambda _repo, _body: True)
    monkeypatch.setattr(freeok, "gateway_up", lambda: True)


def _failed(error: str, stage: str = "implement", **extra: object) -> store.RunState:
    st = store.RunState(task_id="umbr0003-1", stage="failed", repo="kuhyx/todo-app", error=error)
    st.extra.update(
        failed_stage=stage, verdict={"kind": freeroute.DIRECT}, check_fixes=5, crash_retries=3, **extra
    )
    return st


def test_t2648_a_free_models_failure_reruns_on_haiku_due_now(tmp_path: Path) -> None:
    st = _failed(MISTRAL, **{freeroute.FREE_FIRST: True})
    assert chain.free_child(st)
    assert revive.revive(st, tmp_path, NOW) is True
    assert (st.stage, st.resume_at, st.error) == (retry.PAUSED, NOW, None)
    assert st.extra["resume_stage"] == "implement"
    assert haikurescue.rescued(st)
    assert not chain.free_child(st)  # off the free route: the plan or the credits run it
    assert "check_fixes" not in st.extra
    assert "crash_retries" not in st.extra


def test_t2687_a_rescued_child_runs_sonnet_and_never_goes_free(tmp_path: Path) -> None:
    st = _failed(MISTRAL)
    revive.haiku_again(st, tmp_path, NOW)
    assert not chain._free(tmp_path, st)
    item = type("Item", (), {"repo": st.repo, "parts": [], "body": "no-limit red"})()
    ticketmodel.mark(st, item, None)  # type: ignore[arg-type]
    assert ticketmodel.of(st) == ticketmodel.SONNET  # T2687: every automatic task on Sonnet, never Haiku


def test_t2648_red_checks_go_back_to_checks_with_a_fresh_budget(tmp_path: Path) -> None:
    st = _failed(GATE_CHECKS, stage="checks")
    assert revive.haiku_again(st, tmp_path, NOW) is True
    assert st.extra["resume_stage"] == "checks"
    assert "check_fixes" not in st.extra


def test_t2648_a_red_pre_push_gate_gets_a_briefed_fix_turn(tmp_path: Path) -> None:
    st = _failed(PRE_PUSH, stage="shipping", ship_fixes=3)
    assert revive.haiku_again(st, tmp_path, NOW) is True
    assert st.extra["resume_stage"] == "implement"
    assert "FAILED: 2 of 29" in st.extra["failure_tail"]
    assert st.extra["ship_fixes"] == 1


def test_t2648_a_failed_deploy_is_not_the_models_it_stays(tmp_path: Path) -> None:
    st = _failed(PHONE, stage="shipping")
    assert revive.haiku_again(st, tmp_path, NOW) is False
    assert (st.stage, st.error) == ("failed", PHONE)


def test_t2648_once_only_a_second_failure_stays_for_kuhy(tmp_path: Path) -> None:
    st = _failed(MISTRAL)
    assert revive.haiku_again(st, tmp_path, NOW) is True
    st.stage, st.error = "failed", "The implement turn failed: haiku gave up"
    st.extra["failed_stage"] = "implement"
    assert revive.revive(st, tmp_path, NOW) is False
    assert st.stage == "failed"


def test_t2648_a_child_of_no_free_note_is_left_alone(tmp_path: Path) -> None:
    st = _failed(MISTRAL)
    st.extra.pop("verdict")
    assert revive.haiku_again(st, tmp_path, NOW) is False


def test_t2648_server_start_revives_the_failed_free_note(tmp_path: Path) -> None:
    run_dir = tmp_path / CARD
    um = store.RunState(task_id=CARD, stage="failed", error="1 of 1 children need you: ...")
    um.extra.update(failed_stage="implement", umbrella={"width": 1, "kids": [], "rounds": []})
    store.save(run_dir, um)
    store.save(child_dir(run_dir, "umbr0003-1"), _failed(MISTRAL))
    assert recovery.interrupted(tmp_path, Notes()) == [CARD]
    st = store.load(child_dir(run_dir, "umbr0003-1"))
    assert st is not None
    assert haikurescue.rescued(st)


def test_t2649_a_phone_failed_deploy_ships_again_once_the_phone_is_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    attached: set[str] = set()
    monkeypatch.setattr(phone, "attached_serials", lambda *_a, **_k: attached)
    st = _failed(PHONE, stage="shipping")
    assert revive.revive(st, tmp_path, NOW) is False  # the phone is still away
    attached.add(phone.SERIAL)
    assert revive.revive(st, tmp_path, NOW) is True
    assert (st.stage, st.error, st.extra[revive.PHONE_RESHIPS]) == ("shipping", None, 1)
    for _ in range(revive.MAX_PHONE_RESHIPS - 1):
        st.stage, st.error, st.extra["failed_stage"] = "failed", PHONE, "shipping"
        assert revive.phone_again(st) is True
    st.stage, st.error, st.extra["failed_stage"] = "failed", PHONE, "shipping"
    assert revive.phone_again(st) is False  # bounded: no loop on a flaky phone


def _engine(root: Path) -> PhoneEngine:
    """Build a PhoneEngine with no dispatcher: the watcher's calls need only the run root and the lock."""
    eng = PhoneEngine.__new__(PhoneEngine)
    eng.client, eng.root, eng.clock = Notes(), root, lambda: NOW  # type: ignore[assignment]
    eng._cv, eng._queue, eng._active = threading.Condition(), deque(), set()
    eng.bus = type("Bus", (), {"publish": lambda *_a: None})()  # type: ignore[assignment]
    return eng


def test_t2649_the_phone_watcher_reships_a_failed_umbrellas_phone_children(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(phone, "attached_serials", lambda *_a, **_k: {phone.SERIAL})
    run_dir = tmp_path / CARD
    um = store.RunState(task_id=CARD, stage="failed", error="1 of 1 children need you: ...")
    um.extra.update(failed_stage="implement", umbrella={"width": 1, "kids": [], "rounds": []})
    store.save(run_dir, um)
    store.save(child_dir(run_dir, "umbr0003-1"), _failed(PHONE, stage="shipping"))
    eng = _engine(tmp_path)
    assert eng.phone_umbrellas() == [CARD]
    assert eng.phone_umbrella_start(CARD) is True
    assert list(eng._queue) == [CARD]
    top, kid = store.load(run_dir), store.load(child_dir(run_dir, "umbr0003-1"))
    assert top is not None
    assert kid is not None
    assert (top.stage, kid.stage, kid.extra[revive.PHONE_RESHIPS]) == ("implement", "shipping", 1)
    assert eng.phone_umbrellas() == []  # nothing owed any more: the next tick leaves it be


def test_t2687_the_watcher_revives_an_umbrella_that_shows_waiting_for_phone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Live (60efce36-0, 3443110d-0, 2026-12-13): the phone_children rest hid the card from the watcher."""
    monkeypatch.setattr(phone, "attached_serials", lambda *_a, **_k: {phone.SERIAL})
    run_dir = tmp_path / CARD
    um = store.RunState(task_id=CARD, stage="failed", error="1 of 1 children wait for the Pixel to attach")
    um.extra.update(failed_stage="implement", umbrella={"width": 1, "kids": [], "rounds": []})
    um.extra[marks.PHONE_KIDS] = {"since": NOW, "children": 1}
    store.save(run_dir, um)
    store.save(child_dir(run_dir, "umbr0003-1"), _failed(PHONE, stage="shipping"))
    eng = _engine(tmp_path)
    assert eng.phone_umbrella_start(CARD) is True
    assert list(eng._queue) == [CARD]
