"""No Pixel: run the deploy on an emulator, and owe the phone the update (T2635, DOCS-errors-phone.md).

A deploy that exits `PHONE_EXIT` could not reach the Pixel. Until now that rested the run (and failed an
umbrella child) on the phone, with the code already on origin. Now the same command runs once more through
`emudeploy.sh`. That script boots an emulator of the deploy's own, points `ADB_SERIAL` at it and sets
`TODOIMPL_DEPLOY_TARGET=emulator`. A green emulator deploy closes the run as deployed and puts the repo on the
phone-owed list (`phoneowed`), and the phone watcher deploys it to the Pixel when the Pixel attaches. A red
emulator deploy, or no emulator at all, keeps the old phone wait, and its tail says what the emulator did.
"""

from __future__ import annotations

import os
import re
import shlex
from pathlib import Path
from typing import TYPE_CHECKING

from . import phone

if TYPE_CHECKING:
    from .checks import CheckResult

PHONE_EXIT = 30  # `phone_deploy.sh` and the repos' own deploys: the Pixel is not reachable
NO_EMULATOR = 31  # `emudeploy.sh`: no emulator came up, so the deploy never ran
SCRIPT = Path(__file__).with_name("emudeploy.sh")
MARK = "emudeploy.sh"  # in a command: it already runs on the emulator
EMU_TAIL = 400  # of the emulator's tail kept next to the phone's


def emulator() -> Path:
    """Return the emulator script `emudeploy.sh` drives (`$TODOIMPL_EMULATOR`, else the user's own)."""
    return Path(
        os.environ.get("TODOIMPL_EMULATOR") or Path.home() / ".claude" / "scripts" / "emulator_run.sh"
    )


# What a deploy prints when the Pixel is away. Repos that exit 1 for it (kartka: "phone 23181JEGR08034 not
# connected", dufs-cloud and todo-app: "phone ... unreachable") read as `PHONE_EXIT` while the Pixel is not in adb
# (T2687): before, they never tried the emulator and their umbrella child sat in Needs you.
PHONE_AWAY = re.compile(
    r"\bphone\b.*\b(?:absent|unreachable|away|not connected|not attached|not in adb)\b|device absent|\(exit 30\)",
    re.IGNORECASE,
)


def says_away(text: str) -> bool:
    """Say whether a deploy's text says the phone is away (absent, unreachable, not connected, exit 30)."""
    return PHONE_AWAY.search(text) is not None


def phone_exit(result: CheckResult) -> bool:
    """Say whether a deploy failed for the Pixel: exit `PHONE_EXIT`, or a red that says so with no Pixel in adb."""
    if result.exit_code == PHONE_EXIT:
        return True
    red = result.exit_code not in (0, None)
    return red and says_away(result.tail) and phone.SERIAL not in phone.attached_serials(phone.adb_command())


def away(result: CheckResult) -> bool:
    """Say whether a deploy failed only because the Pixel is unreachable and an emulator can stand in."""
    return MARK not in result.command and emulator().is_file() and phone_exit(result)


def command(deploy: str, holder: str) -> str:
    """Return `deploy` run on an emulator that belongs to `holder` (the deploy unit's name)."""
    return f"EMULATOR_HOLDER={shlex.quote(holder)} bash {shlex.quote(str(SCRIPT))} {shlex.quote(deploy)}"


def green_tail(phone: str, emu: str) -> str:
    """Return the evidence of an emulator deploy that stood in for the Pixel."""
    return (
        f"{emu.strip()}\n(the Pixel was unreachable: {phone.strip()[-200:]}; it gets this when it attaches)"
    )


def red_tail(phone: str, emu_exit: int | None, emu: str) -> str:
    """Return the phone's tail plus what the emulator did instead (no emulator, or its own red)."""
    why = (
        "no emulator came up"
        if emu_exit == NO_EMULATOR
        else f"the emulator deploy failed too (exit {emu_exit})"
    )
    return f"{phone.strip()}\n{why}: {emu.strip()[-EMU_TAIL:]}"
