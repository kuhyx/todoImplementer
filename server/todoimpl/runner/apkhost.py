"""The host of one release install: `python -m todoimpl.runner.apkhost <run> <repo> <sha> <workflow> <pkg>`.

Runs as its own unit while Ship waits (`apkrelease`, T2686). It waits for the workflow's GitHub run of the
pushed commit, finds the release whose target is that commit and that carries an `.apk`, downloads it, and,
holding the app's phone lease with its signer checked (`apkguard`), installs it on the Pixel with
`adb install -r` (data-preserving). Then it reads the installed version back (`dumpsys package`) and compares
it with the release's (`<name>-<semver>-build.<code>.apk`, or the tag). It never uninstalls, never clears
data, and a signature mismatch is reported, never worked around. A protected app (phone_protect.sh: kuhy's
workout app) installs too (kuhy, 2026-12-07: "make todo implementer be able to install it itself"):
`install -r` of main's signer-checked CI release keeps its data and, per phone_protect.sh, an open app is
no reason to wait; never an older version, and the destructive actions stay out for every package.
`<run>/apk/exit.json` gets the record (`commit`, `ok`, `exit`, `tail`, and `log`: a red CI run's failed
steps) whatever happens; `<run>/apk/step.txt` says what it waits on now, for the card.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .apkguard import (
    CI_RED,
    CRASHED,
    INSTALL_RED,
    LATE,
    NO_RELEASE,
    SIGNER,
    WRONG_VERSION,
    Stop,
    check_signer,
    leased,
)
from .emudeploy import PHONE_EXIT
from .files import write_json
from .phone import SERIAL, adb_command, attached_serials

if TYPE_CHECKING:
    from collections.abc import Sequence

DIR = "apk"
EXIT_FILE = "exit.json"
STEP_FILE = "step.txt"
GH_TIMEOUT, INSTALL_TIMEOUT = 120.0, 600.0
LOG_CHARS = 4000  # of a red CI run's failed-step log: the fix turn's brief
CONTAINS_LOOKS = 5  # newest .apk releases asked whether their commit contains the shipped one
_VERSION = re.compile(r"(\d+\.\d+\.\d+)-build\.(\d+)")
_SIGNER = re.compile(r"INSTALL_FAILED_UPDATE_INCOMPATIBLE|signatures? do not match|uninstall", re.IGNORECASE)


def limits() -> tuple[float, float, float]:
    """Return (poll, appear, run_max) seconds: how often GitHub is asked, how long a run may take.

    `appear` bounds the wait for the run to show up, `run_max` for it to finish. The env overrides them
    (tests: `TODOIMPL_APK_POLL`, `TODOIMPL_APK_APPEAR`, `TODOIMPL_APK_RUN_MAX`).
    """
    env = os.environ.get
    return (
        float(env("TODOIMPL_APK_POLL", "15")),
        float(env("TODOIMPL_APK_APPEAR", "900")),  # a push's run shows up in seconds; 15 min is lost
        float(env("TODOIMPL_APK_RUN_MAX", "3600")),  # a release build takes 4-8 min
    )


def _gh(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        ["gh", *args],  # noqa: S607 - gh from PATH, as everywhere in the board
        capture_output=True, text=True, timeout=GH_TIMEOUT, check=False,
    )  # fmt: skip


def _adb(*args: str, timeout: float = GH_TIMEOUT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [adb_command(), "-s", SERIAL, *args], capture_output=True, text=True, timeout=timeout, check=False
    )


def _step(run_dir: Path, text: str) -> None:
    (run_dir / DIR / STEP_FILE).write_text(text, encoding="utf-8")


def ci_run(run_dir: Path, repo: str, sha: str, workflow: str) -> dict[str, Any]:
    """Wait for the workflow's run of `sha` to finish green and return it; Stop when red or too late."""
    poll, appear, run_max = limits()
    start, last = time.monotonic(), ""
    while True:
        done = _gh("run", "list", "-R", repo, "--workflow", workflow, "--commit", sha,
                   "--json", "databaseId,status,conclusion,url", "--limit", "5")  # fmt: skip
        try:
            runs = json.loads(done.stdout) if done.returncode == 0 else []
        except ValueError:
            runs = []
        last = done.stderr.strip()[-200:] if done.returncode else last
        waited = time.monotonic() - start
        if runs and (found := runs[0]).get("status") == "completed":
            if found.get("conclusion") != "success":
                why = f"CI run {found.get('url')} of {workflow} ended {found.get('conclusion')}"
                raise Stop(CI_RED, why, failed_log(repo, found))
            return dict(found)
        if runs:
            _step(run_dir, f"waiting for CI run {found.get('url', '')} ({found.get('status')})")
            if waited > run_max:
                why = f"CI run {found.get('url')} still {found.get('status')} after {run_max / 60:g} min"
                raise Stop(LATE, why)
        elif waited > appear:
            gh = f" (gh: {last})" if last else ""
            raise Stop(
                NO_RELEASE, f"no {workflow} run for {sha[:12]} on GitHub after {appear / 60:g} min{gh}"
            )
        else:
            _step(run_dir, f"waiting for the {workflow} run of {sha[:12]} to start on GitHub")
        time.sleep(poll)


def failed_log(repo: str, run: dict[str, Any]) -> str:
    """Return the tail of a red run's failed steps (`gh run view --log-failed`): what the fix turn reads."""
    done = _gh("run", "view", str(run.get("databaseId", "")), "-R", repo, "--log-failed")
    said = (
        done.stdout if done.returncode == 0 else f"(gh run view --log-failed: {done.stderr.strip()[-300:]})"
    )
    return said[-LOG_CHARS:]


def skipped_jobs(repo: str, run: dict[str, Any]) -> list[str]:
    """Return the names of the jobs a finished run skipped (`gh run view --json jobs`), [] when unknown."""
    done = _gh("run", "view", str(run.get("databaseId", "")), "-R", repo, "--json", "jobs")
    try:
        jobs = json.loads(done.stdout).get("jobs", []) if done.returncode == 0 else []
    except ValueError, AttributeError:
        return []
    return [
        str(job.get("name", ""))
        for job in jobs
        if isinstance(job, dict) and job.get("conclusion") == "skipped"
    ]


def _apk(row: dict[str, Any]) -> tuple[str, str, str, int] | None:
    """Return (tag, asset, versionName, versionCode) of a release row that carries a versioned .apk."""
    for asset in row.get("assets", []):
        name = str(asset.get("name", ""))
        found = _VERSION.search(name) or _VERSION.search(str(row.get("tag_name", "")))
        if name.endswith(".apk") and found:
            return str(row["tag_name"]), name, found.group(1), int(found.group(2))
    return None


def contains(repo: str, sha: str, tag: str) -> bool:
    """Say whether the commit `tag` points at is `sha` or descends from it (GitHub's compare)."""
    done = _gh("api", f"repos/{repo}/compare/{sha}...{tag}", "--jq", ".status")
    return done.returncode == 0 and done.stdout.strip() in {"ahead", "identical"}


def release(repo: str, sha: str) -> tuple[str, str, str, int]:
    """Return (tag, asset, versionName, versionCode) of the release of `sha` with an .apk; Stop if none.

    The release whose target is `sha` wins. Failing that, the newest release with an .apk whose tagged
    commit contains `sha` (at most `CONTAINS_LOOKS` asked): live (3443110d-8, 3443110d-35, kuhyx/tutor,
    2026-12-13), a tag run recorded `main` as its target, and three children shipped to tutor at once, so
    06dfe93 got no release of its own while v1.0.12 (aeb16d8, on top of it) carried its fix. Both waited
    for ever on "no release targets 06dfe9394f46".
    """
    done = _gh("api", f"repos/{repo}/releases?per_page=30")
    try:
        rows = json.loads(done.stdout) if done.returncode == 0 else []
    except ValueError:
        rows = []
    rows = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    for row in rows:
        if row.get("target_commitish") == sha and (hit := _apk(row)) is not None:
            return hit
    built = [hit for row in rows if not row.get("draft") and (hit := _apk(row)) is not None]
    for hit in built[:CONTAINS_LOOKS]:  # newest first, as GitHub lists them
        if contains(repo, sha, hit[0]):
            return hit
    why = done.stderr.strip()[-200:] or "none with an .apk named <app>-<x.y.z>-build.<code>.apk"
    raise Stop(NO_RELEASE, f"the CI run is green but no release of {repo} targets {sha[:12]}: {why}")


def installed(package: str) -> tuple[str, int] | None:
    """Return the Pixel's (versionName, versionCode) of `package`, None when it is not installed."""
    out = _adb("shell", "dumpsys", "package", package).stdout
    name, code = re.search(r"versionName=(\S+)", out), re.search(r"versionCode=(\d+)", out)
    return (name.group(1), int(code.group(1))) if name and code else None


def install(run_dir: Path, repo: str, sha: str, workflow: str, package: str) -> str:
    """Do it all; return the evidence line, or Stop."""
    found = ci_run(run_dir, repo, sha, workflow)
    try:
        tag, asset, name, code = release(repo, sha)
    except Stop as stop:
        # A green run that skipped jobs and published nothing: its own change filter judged the push
        # not to touch the app (signal-bot ci.yml, 0aa74ed: a job-level `if` the workflow reader cannot see).
        if stop.code == NO_RELEASE and (skipped := skipped_jobs(repo, found)):
            names = ", ".join(skipped)
            return (
                f"CI run {found.get('url')} skipped {names}, published no release: no APK owed to the Pixel"
            )
        raise
    want = f"{name} ({code})"
    if SERIAL not in attached_serials(adb_command()):
        away = f"the phone is unreachable (Pixel {SERIAL} not in adb, exit 30)"
        raise Stop(PHONE_EXIT, f"release {tag} is built; {away}: it installs {want} when the Pixel attaches")
    if (have := installed(package)) is not None and have[1] >= code:
        return f"the Pixel already has {package} {have[0]} ({have[1]}), release {tag} is {want}"
    _step(run_dir, f"downloading {asset}")
    folder = run_dir / DIR / "download"
    done = _gh("release", "download", tag, "-R", repo, "--pattern", asset, "-D", str(folder), "--clobber")
    if done.returncode != 0 or not (folder / asset).is_file():
        raise Stop(NO_RELEASE, f"gh release download {tag} failed: {done.stderr.strip()[-300:]}")
    _step(run_dir, f"waiting for the phone lease of {package}, then installing {want} on the Pixel")
    with leased(SERIAL, package, f"todoImplementer Ship is installing {asset}"):
        apk = check_signer(_adb, folder / asset, package)  # a mismatch stops before adb is asked
        _step(run_dir, f"installing {package} {want} on the Pixel")
        out = _adb("install", "-r", str(apk), timeout=INSTALL_TIMEOUT)
        have = installed(package)
    said = f"{out.stdout}{out.stderr}".strip()
    if _SIGNER.search(said):
        raise Stop(SIGNER, f"adb install -r of {asset} refused (signature): {said[-300:]}. The board never "
                           "uninstalls or clears data: kuhy decides")  # fmt: skip
    if out.returncode != 0 or "Success" not in said:
        raise Stop(INSTALL_RED, f"adb install -r of {asset} failed: {said[-300:]}")
    if have != (name, code):
        raise Stop(WRONG_VERSION, f"installed {asset}, but the Pixel reports {package} {have}, not {want}")
    key = (
        "" if apk == folder / asset else ", its key rotated from the debug key to the release key, data kept"
    )
    return f"installed {package} {want} from release {tag} (CI run {found.get('url')}) on the Pixel{key}"


def main(argv: Sequence[str] | None = None) -> int:
    """Install the release named by `<run_dir> <repo> <sha> <workflow> <package>` and write the record."""
    args = list(sys.argv[1:] if argv is None else argv)
    run_dir, repo, sha, workflow, package = Path(args[0]), *args[1:5]
    (run_dir / DIR).mkdir(parents=True, exist_ok=True)
    row: dict[str, Any] = {"commit": sha, "workflow": workflow, "package": package}
    try:
        row.update(exit=0, tail=install(run_dir, repo, sha, workflow, package))
    except Stop as stop:
        row.update(exit=stop.code, tail=stop.why, log=stop.log)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:  # gh or adb gone, hung, odd
        row.update(exit=CRASHED, tail=f"the release install crashed: {exc!r}"[-600:])
    write_json(run_dir / DIR / EXIT_FILE, {**row, "ok": row["exit"] == 0, "ended": time.time()})
    return 0


if __name__ == "__main__":
    sys.exit(main())
