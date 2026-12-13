"""Children that wait only for the Pixel, and turns whose unit systemd could not start (T2649, T2687).

Split out of `revive.py` (whose `revive` chains these): a child whose deploy failed only for the phone ships
again once it is back; a child resting on `A:` with an untried phone wait gets its phone-attached live check;
an umbrella whose every open child is one of these waits for the Pixel instead of Needs you (`phone_only`).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from todoimpl.board import state as store
from todoimpl.board.parse import StateError
from todoimpl.errors import marks
from todoimpl.runner import phone, retry
from todoimpl.runner.pipeline import WORK_STAGES

from .bounce import phone_away, undeployed
from .store import children_root

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.board.state import RunState

DROPPED = ("failed_stage", "retry_reason", "ship_resumes")  # a revived Ship starts its resume count afresh
COUNTERS = (  # a child's bounds: a Retry or a Haiku rerun starts them afresh
    "bounces", "live_fixes", "check_fixes", "nudges", "nudge", "retries", "crash_retries", "ask_grants",
    "ask_grant_total", "ask_forms", "ask_form_total", "ship_resumes", "self_resumes", "link_nudges",
    "ship_fixes", "deploy_fixes", "reship", "gate_kills", "gate_waits", "deploy_kills", "proof_rounds",
    "gate_job", "zero_done_retry", "implement_nudges", "drift_seen", "drift_fixes", "release_revives",
)  # fmt: skip


def back_to(st: RunState, stage: str) -> None:
    """Send a failed card or child back to `stage`: no error, no tag, Claude's again."""
    st.stage, st.error, st.last_tag, st.assignee = stage, None, None, "claude"
    for key in DROPPED:
        st.extra.pop(key, None)


PHONE_RESHIPS = "phone_reships"  # deploys a child shipped again once the phone was back (T2649)
MAX_PHONE_RESHIPS = 3


def phone_due(st: RunState) -> bool:
    """Say whether a child failed its deploy only for the phone, with reships left (T2649); no adb call."""
    if st.stage != "failed" or st.extra.get("failed_stage") != "shipping" or not undeployed(st):
        return False
    return phone_away(st.error or "") and int(st.extra.get(PHONE_RESHIPS, 0)) < MAX_PHONE_RESHIPS


def phone_owing(run_dir: Path) -> bool:
    """Say whether the umbrella at `run_dir` has a child `phone_due` (the phone watcher asks, T2649)."""
    for path in sorted(children_root(run_dir).glob("*/state.json")):
        try:
            st = store.load(path.parent)
        except StateError:
            continue
        if st is not None and (phone_due(st) or phone_asks(st)):
            return True
    return False


def phone_asks(st: RunState) -> bool:
    """Say whether a child rests on `A:` with a phone wait the Pixel has not tried; no adb call (T2687)."""
    wait = st.extra.get("waiting_phone")
    return (
        st.last_tag == "A"
        and st.stage in WORK_STAGES
        and isinstance(wait, dict)
        and not wait.get(phone.TRIED)
    )


def phone_only(st: RunState | None) -> bool:
    """Say whether a child that is not done waits only for the Pixel (T2687).

    A deploy the phone was away for (pushed, not deployed; or deployed and the release waits to install), with
    reships left, or a turn that rests on `A:` with a phone wait the Pixel has not tried. Live (3443110d-0,
    2026-12-11): 18 of 38 children waited for the Pixel, the card sat in Needs you and each babysitter retry
    ran every kartka child's turns again.
    """
    return st is not None and (phone_due(st) or phone_asks(st))  # both bounded: no wait for ever


def phone_again(st: RunState, run_dir: Path | None = None) -> bool:
    """Ship a pushed child again whose deploy failed only for the phone, now the phone is back (T2649).

    Live (04ad52f9, 2026-12-04): eight children sat `failed` on "phone unreachable" after the Pixel came back;
    the phone watcher requeues only top-level cards. Bounded: `MAX_PHONE_RESHIPS` per child, no loop.
    """
    if run_dir is not None and phone_asks(
        st
    ):  # a turn that asked for the Pixel: its phone-attached live check (T2687)
        return phone.attach_if_present(st, run_dir)
    if not phone_due(st) or phone.SERIAL not in phone.attached_serials(phone.adb_command()):
        return False
    st.extra[PHONE_RESHIPS] = int(st.extra.get(PHONE_RESHIPS, 0)) + 1
    st.extra.pop(marks.PHONE, None)
    back_to(st, "shipping")
    return True


NO_RELEASE = re.compile(r"no release of \S+ targets [0-9a-f]+")
RELEASE_REVIVES = "release_revives"  # Ships sent back to wait for a release that contains the commit
MAX_RELEASE_REVIVES = 2


def release_again(st: RunState) -> bool:
    """Ship a pushed child again whose install found no release of its exact commit, twice at most.

    Live (3443110d-8, 3443110d-35, kuhyx/tutor, 2026-12-13): the install looked only for a release targeting
    the pushed commit. A later release on top of it carries the fix too (`apkhost.release` takes it now), so
    the Ship's install wait can find one: no kuhy needed.
    """
    if st.stage != "failed" or st.extra.get("failed_stage") != "shipping" or not undeployed(st):
        return False
    used = int(st.extra.get(RELEASE_REVIVES, 0))
    if used >= MAX_RELEASE_REVIVES or not NO_RELEASE.search(st.error or ""):
        return False
    st.extra[RELEASE_REVIVES] = used + 1
    st.extra.pop(marks.PHONE, None)
    back_to(st, "shipping")
    return True


RED_REBASE = "Checks went red after the rebase on "
REBASE_REVIVES = "rebase_revives"  # Ships sent back with fresh fix turns after their red-after-rebase bound
MAX_REBASE_REVIVES = 1


def rebase_again(st: RunState) -> bool:
    """Ship a child again, its fix turns afresh, whose checks stayed red after the rebase; once (T2687).

    Live (3443110d-36 diet-guard, 60efce36-16 tutor, 2026-12-13): the bound of 2 fix turns ran out on a test
    over its time cap, before the brief said a timeout is the turn's to fix; the card then waited on kuhy.
    """
    if st.stage != "failed" or st.extra.get("failed_stage") != "shipping":
        return False
    used = int(st.extra.get(REBASE_REVIVES, 0))
    if used >= MAX_REBASE_REVIVES or not (st.error or "").startswith(RED_REBASE):
        return False
    st.extra[REBASE_REVIVES] = used + 1
    st.extra.pop("ship_fixes", None)
    back_to(st, "shipping")
    return True


UNIT_FAIL = re.compile(r"^could not start the (?:turn|gate) unit ")
UNIT_REVIVES = "unit_revives"  # times a child went back after systemd could not start its turn's unit (T2687)
MAX_UNIT_REVIVES = 3
UNIT_WHY = (
    "systemd could not start the turn's unit (no threads or processes left for a moment): it runs again"
)


def unit_again(st: RunState, now: float) -> bool:
    """Send a child back to its stage when systemd could not start its unit, `MAX_UNIT_REVIVES` times (T2687).

    Live (3443110d-33, 2026-12-11 18:16): the PC ran out of threads for a minute ("can't start new thread",
    "Failed to spawn executor: Resource temporarily unavailable"); `systemd-run` failed and the tutor child
    sat in Needs you, though nothing was wrong with the task or the board.
    """
    if st.stage != "failed" or not UNIT_FAIL.match(st.error or ""):
        return False
    used = int(st.extra.get(UNIT_REVIVES, 0))
    if used >= MAX_UNIT_REVIVES:
        return False
    stopped = st.extra.get("failed_stage")
    back_to(st, stopped if stopped in WORK_STAGES else "implement")
    st.extra[UNIT_REVIVES] = used + 1
    st.extra.pop("crash_retries", None)
    retry.pause(st, now, UNIT_WHY, "crash")
    return True


def phone_rest(um: RunState, needy: list[RunState | None], now: float) -> bool:
    """Mark the umbrella as waiting for the Pixel when every open child waits only for it; True if it does."""
    if not needy or not all(phone_only(st) for st in needy):
        return False
    um.extra[marks.PHONE_KIDS] = {"since": now, "children": len(needy)}
    return True
