"""Children that already failed for a reason Claude can fix go back to work when the server starts (T2344).

A child that failed before `shipfix.heal` existed (or under an older server) sits in `failed` with only its
error text: a killed or red gate step, a missing `- deploy:` line, a red or killed deploy. The text (and the
deploy's own record for its log tail) rebuilds the failure, and `shipfix.heal` decides as it would have live:
a plain rerun enters `shipping` at once (the restart was the wait), a fix turn enters `implement` with its
brief. The bound is counted and saved before any drive, so restarts never revive a child without end. A
child whose failure needs kuhy, or whose bound is spent, stays as it is. `ship_kind`/`ship_on` (a text the
board heals itself: a cut Ship, dirty deploys) serve server start's top-level cards too, once a text (T2517).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from todoimpl.board import state as store
from todoimpl.board.parse import StateError
from todoimpl.errors import marks
from todoimpl.runner import chain, deployheal, freeroute, haikurescue, live, phone, retry, shipfix
from todoimpl.runner.deploy import DeployFailedError
from todoimpl.runner.deployhost import DEPLOY_DIR, EXIT_FILE
from todoimpl.runner.deployline import PREFIX, NoDeployLineError
from todoimpl.runner.files import NeedsYouError, read_json
from todoimpl.runner.gate import GateRedError
from todoimpl.runner.pipeline import WORK_STAGES
from todoimpl.runner.restart import INTERRUPTED
from todoimpl.runner.worktree import repo_dir

from . import scope
from .bounce import phone_away, undeployed
from .store import children_root

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.board.state import RunState

GATE = re.compile(r"^Pre-push gate step (\S+) is red \((?:exit (-?\d+)|timed out)\):\n?(.*)\Z", re.DOTALL)
DEPLOY = re.compile(rf"^{PREFIX}: deploy failed \((?:exit (-?\d+)|timed out)\)")
NO_LINE = re.compile(rf"^{PREFIX}: .* declares no deploy: command in CLAUDE\.md$")
DROPPED = ("failed_stage", "retry_reason", "ship_resumes")  # a revived Ship starts its resume count afresh
LEGACY = "stops on uncommitted edits"  # the dirty text before T2507: its Ship now sets strays aside (T2512)
REFUSALS = "refusal_revives"  # the T2511 server's mark: its refusal kind is spent
KINDS = "ship_revives"  # the self-heal texts a card already shipped again for, each once: no loop (T2517)
GATEWAY = "gateway_revives"  # a child sent back once after a free model's gateway failed it (T2637)
FREE_FAIL = re.compile(retry.FREE_BUSY, re.IGNORECASE)
GATEWAY_WHY = "the free models' gateway failed this turn, not the task: it runs again"
COUNTERS = (  # a child's bounds: a Retry or a Haiku rerun starts them afresh
    "bounces", "live_fixes", "check_fixes", "nudges", "nudge", "retries", "crash_retries", "ask_grants",
    "ask_grant_total", "ask_forms", "ask_form_total", "ship_resumes", "self_resumes", "link_nudges",
    "ship_fixes", "deploy_fixes", "reship", "gate_kills", "gate_waits", "deploy_kills", "proof_rounds",
    "gate_job", "zero_done_retry", "implement_nudges",
)  # fmt: skip


def _code(text: str | None) -> int | None:
    return None if text is None else int(text)


def rebuilt(st: RunState, run_dir: Path) -> GateRedError | NoDeployLineError | DeployFailedError | None:
    """Return the failure a child's error text names, when it is one `shipfix.heal` routes; else None."""
    text = st.error or ""
    if found := GATE.match(text):
        return GateRedError(text, found.group(1), _code(found.group(2)), found.group(3))
    if NO_LINE.match(text):
        return NoDeployLineError(text)
    if found := DEPLOY.match(text):
        record = read_json(run_dir / DEPLOY_DIR / EXIT_FILE)
        tail = str(record.get("tail") or "") if isinstance(record, dict) else ""
        return DeployFailedError(text, _code(found.group(1)), tail or text)
    return None


def _checkout(st: RunState) -> Path | None:
    try:
        return repo_dir(st.repo)
    except NeedsYouError:
        return None


def _kind(st: RunState, run_dir: Path) -> str | None:
    """Name the self-heal text a failed Ship carries when it may ship again now, no fix turn, no kuhy (T2510).

    A Ship an older server parked after restarts; a deploy kuhy's edits blocked, once the files his step names
    are clean again; a red deploy whose log only refused a dirty checkout, or the dirty text before T2507.
    """
    text = st.error or ""
    if text.startswith(INTERRUPTED):
        return "interrupted"
    if deployheal.is_step(text):
        checkout = _checkout(st)
        try:
            clean = checkout is not None and not deployheal.still_dirty(checkout, deployheal.files_of(text))
        except NeedsYouError:  # his own git holds a lock there: look again next time
            clean = False
        return "dirty" if clean else None
    record = read_json(run_dir / DEPLOY_DIR / EXIT_FILE)
    tail = str(record.get("tail") or "") if isinstance(record, dict) else ""
    return "refused" if (DEPLOY.match(text) and deployheal.blocked(tail)) or LEGACY in text else None


def _back_to(st: RunState, stage: str) -> None:
    st.stage, st.error, st.last_tag, st.assignee = stage, None, None, "claude"
    for key in DROPPED:
        st.extra.pop(key, None)


def ship_kind(st: RunState, run_dir: Path) -> str | None:
    """Return the self-heal text a failed Ship may ship again for now, not yet spent; else None (T2517)."""
    failed = st.extra.get("failed_stage")
    if st.stage != "failed" or failed not in ("shipping", "gate"):  # "gate": a cut Ship's legacy form
        return None
    kind = _kind(st, run_dir)
    spent = [*st.extra.get(KINDS, []), *(["refused"] if st.extra.get(REFUSALS) else [])]
    if kind is None or kind in spent or (failed == "gate" and kind != "interrupted"):
        return None
    return kind


def ship_on(st: RunState, kind: str) -> None:
    """Send a card or child back to `shipping` for `kind`, spending it: each text revives once, no loop."""
    st.extra[KINDS] = [*st.extra.get(KINDS, []), kind]
    if kind == "dirty":
        st.extra.pop("retries", None)  # the ladder starts afresh
    _back_to(st, "shipping")


def ship_again(st: RunState, run_dir: Path) -> bool:
    """Send a card or child a self-heal text parked back to `shipping`; True when it did."""
    if (kind := ship_kind(st, run_dir)) is None:
        return False
    ship_on(st, kind)
    return True


def gateway_again(st: RunState, now: float) -> bool:
    """Send a child a free model's gateway failed back to work, once; True when it did (T2637).

    Live (2026-11-29): a logged-out kilo-gateway answered 401 to three no-limit children before such a 401
    waited on the retry ladder (545088e); each spent its crash budget and sat `failed` for good, though the
    task was never at fault. The child rests due now on its stage, so a running drive starts it within
    seconds; its crash and retry counts start afresh. A second such failure stays: no loop.
    """
    if st.stage != "failed" or st.extra.get(GATEWAY) or not FREE_FAIL.search(st.error or ""):
        return False
    stopped = st.extra.get("failed_stage")
    _back_to(st, stopped if stopped in WORK_STAGES else "implement")
    st.extra[GATEWAY] = 1
    for key in ("crash_retries", "retries"):
        st.extra.pop(key, None)
    retry.pause(st, now, GATEWAY_WHY, "gateway")
    return True


def _shipfix(st: RunState, run_dir: Path, now: float) -> bool:
    """Send a child that failed in Ship back to work when `shipfix.heal` would; True when it did."""
    if st.stage != "failed" or st.extra.get("failed_stage") != "shipping":
        return False
    if (err := rebuilt(st, run_dir)) is None:
        return False
    try:
        shipfix.heal(st, err, now)
        stage = "implement"
    except retry.RetryLaterError:
        stage = "shipping"
    except NeedsYouError:  # kuhy's, or the bound is spent: nothing was counted
        return False
    _back_to(st, stage)
    return True


def haiku_again(st: RunState, run_dir: Path, now: float) -> bool:
    """Send a free child the free models failed back to work on Haiku 5.5, once; True when it did (T2648).

    Any failure of its own work counts: a free model's error, a red gate after its fix turns, a refusal. A
    pushed child whose deploy failed is not the model's (a phone away, kuhy's edits) and stays. Its counts
    start afresh, so Haiku gets the full fix budget; a red pre-push gate gets a fix turn with its tail.
    """
    if st.stage != "failed" or haikurescue.rescued(st) or not chain.free_child(st):
        return False
    stopped = st.extra.get("failed_stage")
    err = rebuilt(st, run_dir) if stopped == "shipping" else None
    if stopped == "shipping" and not isinstance(err, GateRedError):
        return False
    st.extra[haikurescue.KEY] = 1
    st.extra.pop(freeroute.FREE_FIRST, None)
    for key in COUNTERS:
        st.extra.pop(key, None)
    if isinstance(err, GateRedError):
        shipfix.heal(st, err, now)  # counts are fresh: always a fix turn, briefed with the gate's tail
        _back_to(st, "implement")
    else:
        _back_to(st, stopped if stopped in WORK_STAGES else "implement")
    retry.pause(st, now, haikurescue.WHY)
    return True


def sonnet_again(st: RunState, run_dir: Path, now: float) -> bool:
    """Rerun an automatic ticket Haiku failed: once more on Haiku, then once on Sonnet (T2651).

    Only a failure of its own work counts, as in `haiku_again`: a pushed child whose deploy failed stays.
    Bounded: `haikurescue.TRIES` Haiku failures, then one Sonnet run; a Sonnet failure stays for kuhy.
    """
    haiku = st.extra.get(haikurescue.TICKET_KEY) == haikurescue.HAIKU
    if st.stage != "failed" or haikurescue.escalated(st) or not haiku:
        return False
    stopped = st.extra.get("failed_stage")
    err = rebuilt(st, run_dir) if stopped == "shipping" else None
    if stopped == "shipping" and not isinstance(err, GateRedError):
        return False
    fails = int(st.extra.get(haikurescue.FAILS, 0)) + 1
    st.extra[haikurescue.FAILS] = fails
    if fails >= haikurescue.TRIES:
        st.extra[haikurescue.SONNET_KEY] = 1
        st.extra[haikurescue.TICKET_KEY] = haikurescue.SONNET
    for key in COUNTERS:
        st.extra.pop(key, None)
    if isinstance(err, GateRedError):
        shipfix.heal(st, err, now)
        _back_to(st, "implement")
    else:
        _back_to(st, stopped if stopped in WORK_STAGES else "implement")
    retry.pause(st, now, haikurescue.SONNET_WHY if fails >= haikurescue.TRIES else haikurescue.AGAIN_WHY)
    return True


LIVE_REVIVES = "live_revives"  # times a child went back to implement after its live-check ladder (T2687)
MAX_LIVE_REVIVES = 2
LIVE_WHY = "its live check still saw work left after its fix rounds: it works on from the report"


def live_again(st: RunState, run_dir: Path, now: float) -> bool:
    """Send a child back to implement when its live check still saw criteria open after the ladder (T2687).

    Live (60efce36-0, 2026-12-08): the dufs-cloud child's third live check read "PARTLY FIXED": the login and
    the queue row now survived a reinstall, but the queued file lost its read grant, and the report said what
    to do next. One fix round and one fresh-session retry were spent, so the child sat in Needs you though the
    work was plainly the session's. It works on from that report, its counts afresh, `MAX_LIVE_REVIVES` times
    per child (a Retry does not reset this bound); the plan's criterion is rescoped to its repo first.
    """
    failed = st.stage == "failed" and st.extra.get("failed_stage") == "live_check"
    if not failed or not (st.error or "").startswith(live.STILL_OPEN):
        return False
    used = int(st.extra.get(LIVE_REVIVES, 0))
    report = str((st.live_check or {}).get("report_md", "")).strip()
    if used >= MAX_LIVE_REVIVES or not report:
        return False
    scope.rescope(run_dir)
    st.extra[LIVE_REVIVES] = used + 1
    for key in COUNTERS:
        st.extra.pop(key, None)
    st.extra["failure_tail"] = report
    _back_to(st, "implement")
    retry.pause(st, now, LIVE_WHY)
    return True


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
        if st is not None and phone_due(st):
            return True
    return False


def phone_again(st: RunState) -> bool:
    """Ship a pushed child again whose deploy failed only for the phone, now the phone is back (T2649).

    Live (04ad52f9, 2026-12-04): eight children sat `failed` on "phone unreachable" after the Pixel came back;
    the phone watcher requeues only top-level cards. Bounded: `MAX_PHONE_RESHIPS` per child, no loop.
    """
    if not phone_due(st) or phone.SERIAL not in phone.attached_serials(phone.adb_command()):
        return False
    st.extra[PHONE_RESHIPS] = int(st.extra.get(PHONE_RESHIPS, 0)) + 1
    st.extra.pop(marks.PHONE, None)
    _back_to(st, "shipping")
    return True


def revive(st: RunState, run_dir: Path, now: float) -> bool:
    """Send a failed child back to work when the board can take it on itself; True when it did."""
    return (
        ship_again(st, run_dir)
        or gateway_again(st, now)
        or _shipfix(st, run_dir, now)
        or haiku_again(st, run_dir, now)
        or sonnet_again(st, run_dir, now)
        or live_again(st, run_dir, now)
        or phone_again(st)
    )


def children(run_dir: Path, now: float) -> int:
    """Revive every child of the umbrella at `run_dir` that `revive` takes, saving each; return how many."""
    revived = 0
    for path in sorted(children_root(run_dir).glob("*/state.json")):
        try:
            st = store.load(path.parent)
        except StateError:
            continue
        if st is not None and revive(st, path.parent, now):
            store.save(path.parent, st)
            revived += 1
    return revived
