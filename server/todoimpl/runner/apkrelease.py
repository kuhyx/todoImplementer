"""Ship puts a repo's CI release APK on the Pixel before the card is done (T2686, DOCS-landing-deploy.md).

kuhy, 2026-12-07: "for me done means installed and deployed on phone/target device". diet-guard's own deploy
updates only the PC; its APK comes from CI (release-apk.yml), and nothing installed it, so card ab42e0a7-0
read done while the Pixel kept 1.0.204. Now, after the push and the repo's deploy are green, a shipped commit
that a release workflow takes (`apkworkflow`) is installed as a third step: `apkhost` runs as its own unit
(like `deployhost`, but outside the gate lock: it mostly waits on GitHub), and Ship waits for its record
while the card reads "shipping: <what it waits on>". The note closes, and the run becomes `shipped`, only
after the install is checked. The Pixel away (exit 30) is a `DeployFailedError`: the run rests as "wait for
phone to connect, then update the app" and the phone watcher ships it again when the Pixel attaches
(`appfix.phone_wait`, `appfix.restart`). Anything else (CI red, no run or release in time, a signature
refusal, the wrong version) stops the run with the reason, in Needs you; Retry waits for GitHub again.
"""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from typing import TYPE_CHECKING, Any

from . import apkhost, apkworkflow, cardslice, deploy, deployline, launch
from .checks import CheckResult, clean_env
from .deploy import DeployFailedError
from .emudeploy import PHONE_EXIT
from .files import NeedsYouError, read_json
from .gate import UNIT_ENV
from .worktree import git

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

PREFIX = deployline.INSTALL_PREFIX
POLL = 1.0
MARGIN = 1800.0  # above the host's own waits: download and install
_run = subprocess.run  # systemd-run: tests swap it


def unit_name(card: str) -> str:
    """`todoimpl-apk-<card>`: one release install per card at a time, found again after a restart."""
    return f"todoimpl-apk-{card}"


def _start(card: str, run_dir: Path, argv: list[str]) -> None:
    """Launch the host as its own unit (tests: a plain detached child); NeedsYouError if that fails."""
    if launch.direct():
        host = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
            argv, env={**clean_env(), "PYTHONPATH": str(launch.SERVER_DIR)}, start_new_session=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )  # fmt: skip
        threading.Thread(target=host.wait, daemon=True).start()
        return
    env = clean_env()
    keep = [f"{key}={env[key]}" for key in (*UNIT_ENV, "TODOIMPL_ADB", "GH_TOKEN") if key in env]
    unit = unit_name(card)
    done = _run(
        ["systemd-run", "--user", "--collect", "--quiet", f"--unit={unit}",
         f"--slice={cardslice.card_slice(run_dir.name)}", "-p", "KillMode=control-group",
         "-p", f"RuntimeMaxSec={_wait():.0f}", "-E", f"PYTHONPATH={launch.SERVER_DIR}",
         *(arg for kv in keep for arg in ("-E", kv)), "--", *argv],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    if done.returncode != 0:
        msg = f"{PREFIX}: could not start the release install unit {unit}: {done.stderr.strip()[:300]}"
        raise NeedsYouError(msg, "run_failed")


def _wait() -> float:
    _, appear, run_max = apkhost.limits()
    return appear + run_max + MARGIN


def _record(
    run_dir: Path, card: str, argv: list[str], commit: str, step: Callable[[str], None]
) -> dict[str, Any]:
    """Wait for the install of `commit`: reuse a green record, wait for a running unit, else start one."""
    folder = run_dir / apkhost.DIR
    record, shown = folder / apkhost.EXIT_FILE, ""
    unit, launched = unit_name(card), False
    deadline = time.monotonic() + _wait()
    while True:
        read = read_json(record)
        done: dict[str, Any] = read if isinstance(read, dict) else {}
        if done.get("commit") == commit and (done.get("ok") or launched):
            return done
        if not launched and not deploy._alive(unit):  # noqa: SLF001 - the one systemctl check
            record.unlink(missing_ok=True)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / apkhost.STEP_FILE).unlink(missing_ok=True)
            _start(card, run_dir, argv)
            launched = True
        try:
            now = (folder / apkhost.STEP_FILE).read_text(encoding="utf-8").strip()
        except OSError:
            now = shown
        if now != shown:
            shown = now
            step(now)
        if time.monotonic() > deadline:
            msg = f"{PREFIX}: the release install did not report within {_wait():g} s: see {folder}"
            raise NeedsYouError(msg, "run_failed")
        time.sleep(POLL)


def run(  # noqa: PLR0913, PLR0917 - one ship's parts
    wt: Path, run_dir: Path, card: str, repo: str | None, branch: str, step: Callable[[str], None]
) -> list[CheckResult]:
    """Install the CI release of the pushed HEAD on the Pixel; [] when no workflow releases an APK of it.

    Raises `DeployFailedError` (exit 30) when the Pixel is away, NeedsYouError for every other failure.
    """
    workflow = apkworkflow.release_workflow(wt, branch)
    if workflow is None or not repo:
        return []
    if (package := apkworkflow.package(wt)) is None:
        msg = f"{PREFIX}: {workflow} releases an APK, but no android/app/build.gradle names its applicationId"
        raise NeedsYouError(msg, "run_failed")
    commit = git(wt, "rev-parse", "HEAD").stdout.strip()
    step(f"waiting for the CI release ({workflow}), then installing it on the Pixel")
    argv = [sys.executable, "-m", "todoimpl.runner.apkhost", str(run_dir), repo, commit, workflow, package]
    done = _record(run_dir, card, argv, commit, step)
    tail, command = str(done.get("tail", "")), f"{workflow}: install the release APK on the Pixel"
    if done.get("ok"):
        return [CheckResult("phone", command, 0, tail, "")]
    if done.get("exit") == PHONE_EXIT:  # the phone watcher ships it again when the Pixel attaches
        away = f"{PREFIX}: {tail}"
        raise DeployFailedError(away, PHONE_EXIT, tail)
    msg = f"{PREFIX}: {tail} (exit {done.get('exit')}; Retry waits for GitHub again)"
    raise NeedsYouError(msg, "run_failed")
