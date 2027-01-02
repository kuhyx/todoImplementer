"""Phone-last flow: `phone_ready.json` or `A: phone:` rests a run as `waiting_phone`."""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    from todoimpl.board.state import RunState


READY = "phone_ready.json"
SERIAL = "23181JEGR08034"
LINK_SUFFIX = ":15555"  # the same phone with no cable, over phone-focus-mode's phone link; `adb -s SERIAL` fits both
TRIED = "tried_attached"
EMULATOR_REPORT = "live_check.emulator.md"
ADB_TIMEOUT = 5.0
DEVICE_COLUMNS = 2


def adb_command() -> str:  # noqa: D103
    return os.environ.get("TODOIMPL_ADB", "adb")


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
