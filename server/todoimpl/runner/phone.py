"""Phone-last flow: `phone_ready.json` or `A: phone:` rests a run as `waiting_phone`."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from typing import TYPE_CHECKING

from .files import read_json
from .stream import last_tag_line

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.board.state import RunState

    from .stream import TurnResult

READY = "phone_ready.json"
SERIAL = "23181JEGR08034"
LINK_SUFFIX = ":15555"  # the same phone with no cable, over phone-focus-mode's phone link; `adb -s SERIAL` fits both
TRIED = "tried_attached"
EMULATOR_REPORT = "live_check.emulator.md"
PHONE_STAGES = ("spec", "plan")  # turns here never stage a phone check: a leftover wait must not bind them
ADB_TIMEOUT = 5.0
DEVICE_COLUMNS = 2
HANDS = "hands_nudged"
REPLIED = "replied"  # set by a turn that took kuhy's reply in (pipeline.Pipeline.turn)
REPLY_CARRY = "reply_carry"  # that reply, kept across the one hands nudge turn
HANDS_ASK = r"\btaps?\b|open .* on the (pixel|phone)|real screen|\bpause\b|look at the phone|\bfeel\b"
PLUG_ASK = r"plug"
HANDS_NUDGE = (
    "(runner) Your last `A:` asks kuhy for phone hands-on work; do not ask kuhy. With the Pixel attached, "
    "do it yourself on your own slot: `~/.claude/scripts/phone_slot.sh acquire`, "
    "`phone_deploy.sh <app_dir> --release --slot`, `phone_vd.sh start <slot pkg>`, then tap/swipe/text/shot "
    "(slot data is sandboxed). A criterion that needs a human sense is `- [~] Cn: skipped: needs a human "
    "sense`. Without the Pixel, stage phone_ready.json and end `A: phone: <one line>`. Then end with "
    "`D:`, `Q:` or `A:`."
)
PHONE_TAG = re.compile(r"^[\s>*_#-]*A[*_]*:[*_]*\s*phone\s*:\s*(.*?)\s*$", re.IGNORECASE | re.MULTILINE)
# A plain `A:` that says the Pixel is away ("the Pixel isn't connected", "once the phone is back on adb").
GONE = re.compile(
    r"\b(?:pixel|phone)\b[^.\n]{0,40}?\b(?:isn't|is not|not|no longer|wasn't|was not)\b[^.\n]{0,25}?"
    r"\b(?:connected|attached|plugged in|on adb|in adb|on usb)\b"
    r"|\b(?:pixel|phone)\b[^.\n]{0,20}\bback on (?:adb|usb)\b",
    re.IGNORECASE,
)


def phone_line(text: str) -> str | None:  # noqa: D103
    found = PHONE_TAG.findall(text)
    return found[-1] if found else None


def gone_line(text: str) -> str | None:
    """Return the sentence of a plain `A:` reply saying the Pixel is away, when adb agrees (T2679).

    bcf6a474-0 (kartka) ended "A: ... the Pixel isn't connected" with no `A: phone:` line, so it rested in
    Needs you showing its last paragraph and nothing restarted it when the Pixel came back.
    """
    found = GONE.search(text)
    if found is None or SERIAL in attached_serials(adb_command()):
        return None
    start = max(text.rfind(".", 0, found.start()), text.rfind("\n", 0, found.start())) + 1
    end = min((i for i in (text.find(".", found.end()), text.find("\n", found.end())) if i >= 0), default=-1)
    return " ".join(text[start : end if end >= 0 else len(text)].split())


def asks_for_hands(text: str, *, plug: bool = True) -> bool:
    """Return whether the final `A:` line asks kuhy for hands-on phone work (`plug` counts when `plug`)."""
    found = last_tag_line(text)
    if found is None or found[0] != "A":
        return False
    pattern = f"{HANDS_ASK}|{PLUG_ASK}" if plug else HANDS_ASK
    return re.search(pattern, found[1], re.IGNORECASE) is not None


def hands_nudge(st: RunState, res: TurnResult, *, attached: bool, info: object) -> bool:
    """Queue ONE runner nudge when a live-check turn asked kuhy for phone hands-on work; True if queued.

    An unattached `A: phone:` is the staged wait for the cable, and an attached `A: phone:` is a lost phone
    (so `plug` is no hands-on ask there). The nudge turn keeps the attached prompt; a second ask just rests.
    """
    if res.tag != "A":
        st.extra.pop(HANDS, None)
        return False
    tagged = phone_line(res.text) is not None
    if st.extra.get(HANDS) or (tagged and not attached) or not asks_for_hands(res.text, plug=not tagged):
        return False
    st.extra[HANDS] = True
    st.extra["nudge"] = HANDS_NUDGE
    st.last_tag = None
    if attached and isinstance(info, dict):
        st.extra.update(phone_attached=True, waiting_phone=info)
    return True


def answered(st: RunState, run_dir: Path, tag: str | None, *, replied: bool) -> bool:
    """Say whether an `A:` live check answers a reply of kuhy's: then it settles on its checklist (T1981).

    kuhy answered the last ask (he sent a note), so the same ask may not rest on him again: the phone wait
    goes, and the checklist decides (`[~]` rows become the after-ship follow-up).
    """
    if not replied or tag != "A":
        return False
    st.extra.pop("waiting_phone", None)
    (run_dir / READY).unlink(missing_ok=True)
    st.last_tag = None
    return True


def adb_command() -> str:  # noqa: D103
    return os.environ.get("TODOIMPL_ADB", "adb")


def pixel_here() -> bool:
    """Say whether kuhy's Pixel is in `adb devices` now: a live check then tests on it first (T2685)."""
    return SERIAL in attached_serials(adb_command())


def after_turn(st: RunState, run_dir: Path, res: TurnResult, stage: str = "") -> None:
    """Record or clear the phone wait after a turn; a staged check turns any non-question tag into `A`.

    A spec or plan turn stages nothing: an old `phone_ready.json` there must not park the card on a phone it
    may already have (T2080), so such a turn only clears a leftover wait.
    """
    attached = bool(st.extra.pop("phone_attached", False))
    if stage in PHONE_STAGES:
        st.extra.pop("waiting_phone", None)
        return
    staged = read_json(run_dir / READY)
    line = phone_line(res.text)
    if line is None and res.tag == "A":  # the phone is away but the reply forgot `A: phone:` (T2679)
        line = gone_line(res.text)
    if attached and line is None:
        (run_dir / READY).unlink(missing_ok=True)
        staged = None
    if res.tag == "Q" or (line is None and not isinstance(staged, dict)):
        st.extra.pop("waiting_phone", None)
        return
    info = staged if isinstance(staged, dict) else st.extra.get("waiting_phone") or {}
    wait = {**info, "note": line} if line else dict(info)
    if attached and line is not None:
        # The phone was in for this turn, so its ask is not the cable: wait for a replug, not a requeue.
        wait[TRIED] = True
    st.extra["waiting_phone"] = wait
    res.tag = st.last_tag = "A"


def attached_serials(adb: str, timeout: float = ADB_TIMEOUT) -> set[str]:
    """Return the serials `adb devices` lists as `device`, linked or cabled alike; no adb or a hang means none."""
    try:
        out = subprocess.run(  # noqa: S603
            [adb, "devices"], capture_output=True, text=True, timeout=timeout, check=False
        ).stdout
    except OSError, subprocess.TimeoutExpired:
        return set()
    rows = (line.split("\t") for line in out.splitlines()[1:])
    ready = (row[0] for row in rows if len(row) == DEVICE_COLUMNS and row[1].strip() == "device")
    return {serial.removesuffix(LINK_SUFFIX) for serial in ready}


def attach(st: RunState, run_dir: Path) -> None:
    """Turn a phone wait into a phone-attached live check; keep the emulator report and the staged deploy."""
    if (run_dir / READY).exists():
        (run_dir / READY).replace(run_dir / "phone_ready.used.json")
    if (run_dir / "live_check.md").exists():
        shutil.copyfile(run_dir / "live_check.md", run_dir / EMULATOR_REPORT)
    st.stage, st.last_tag, st.error = "live_check", None, None
    st.extra["phone_attached"] = True
    for key in ("live_fixes", "nudges"):
        st.extra.pop(key, None)


def attach_if_present(st: RunState, run_dir: Path, tag: str | None = "A") -> bool:
    """Attach a run whose untried phone wait meets the Pixel in `adb devices`; True when it did (T2083).

    The server checks adb itself, so a session never rests on "plug in the Pixel" while it is in. A wait
    already tried with the phone attached stays (it waits for a replug), so this cannot loop.
    """
    wait = st.extra.get("waiting_phone")
    if tag != "A" or not isinstance(wait, dict) or wait.get(TRIED):
        return False
    if SERIAL not in attached_serials(adb_command()):
        return False
    attach(st, run_dir)
    return True
