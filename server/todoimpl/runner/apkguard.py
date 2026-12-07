"""Before a release install touches the Pixel: the app's phone lease and the APK's signer (T2686).

kuhy, 2026-12-07, on what the first version left out: "cover it". `apkhost` used to run `adb install -r`
with no lease (another session driving the same app could be mid-test) and trusted adb's own signature
refusal. Now, like `~/.claude/scripts/phone_deploy.sh`:

- the install holds a package lease from `python_pkg.phone_lease` (kuhy's testsAndMisc, shared with every
  session and phone_deploy) for its whole time on the phone. A lease held elsewhere past `lease_wait()` is
  exit 52, "busy, rerun later": the Ship ladder runs it again (`shipfix.BUSY_EXIT`). A lease tool that is
  missing or broken is exit 40 and nothing is installed (fails closed, as phone_deploy does);
- before the install, apksigner reads the downloaded APK's certificate. It must be the installed app's (an
  `adb pull` of its base.apk), or, with the app not on the Pixel, `EXPECTED_SIGNER_SHA256` (kuhy's release
  key, the one CI signs with). The one mismatch it mends: the Pixel's app on this PC's debug key and the APK
  on kuhy's release key, which `apkrotate` re-signs with the debug -> release lineage so `install -r` keeps
  the data (kuhy: "make the phone resilient to losing data when the app gets uninstalled"). Any other
  mismatch is exit 32 before adb is asked: the board never uninstalls and never clears data, kuhy decides.
  No apksigner is exit 41, never a skip.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import TYPE_CHECKING

from . import apkrotate

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

CI_RED, NO_RELEASE, LATE, SIGNER, INSTALL_RED, WRONG_VERSION, CRASHED = 2, 3, 4, 32, 35, 36, 70
LEASE_RED, NO_SIGNER, BUSY = 40, 41, 52  # BUSY: shipfix.BUSY_EXIT, the ladder reruns the Ship later
EXPECTED_SIGNER_DEFAULT = (
    "9dcc2e6c053c44bb0507903b9dd351015ea7d4315b6ee6c853dd8d807b98f846"  # phone_deploy.sh
)
LEASE_TTL = 900.0  # above the host's INSTALL_TIMEOUT (600 s) and the signer check
TOOL_TIMEOUT = 120.0
_DIGEST = re.compile(r"SHA-256 digest:\s*([0-9a-f]{64})", re.IGNORECASE)


class Stop(Exception):  # noqa: N818 - one way out of the host, with its exit code and reason
    """End the host with `code` and `why` (the card's text); `log` is what the fix turn reads (a CI log)."""

    def __init__(self, code: int, why: str, log: str = "") -> None:  # noqa: D107
        super().__init__(code, why)
        self.code, self.why, self.log = code, why, log


def lease_wait() -> float:
    """Seconds to wait in the lease queue (`TODOIMPL_APK_LEASE_WAIT`, default 10 min)."""
    return float(os.environ.get("TODOIMPL_APK_LEASE_WAIT", "600"))


def _lease(owner: str, *args: str) -> subprocess.CompletedProcess[str]:
    """Run the phone_lease CLI (`TODOIMPL_PHONE_LEASE`: another command, tests) as `owner`."""
    pkg_dir = Path(os.environ.get("PHONE_LEASE_PKG_DIR") or Path.home() / "src" / "testsAndMisc")
    own = os.environ.get("TODOIMPL_PHONE_LEASE")
    argv = [own] if own else ["python3", "-m", "python_pkg.phone_lease"]
    env = {**os.environ, "PHONE_LEASE_OWNER": owner, "PYTHONPATH": str(pkg_dir)}
    return subprocess.run(  # noqa: S603 - fixed argv, no shell
        [*argv, *args], cwd=pkg_dir if pkg_dir.is_dir() else None, env=env,
        capture_output=True, text=True, timeout=lease_wait() + TOOL_TIMEOUT, check=False,
    )  # fmt: skip


@contextmanager
def leased(serial: str, package: str, note: str) -> Iterator[None]:
    """Hold the package lease of `package` on `serial` while the block runs; Stop when it cannot be had."""
    owner = f"todoimpl-apk:{os.getpid()}"  # a pid: the lease drops at once if this host dies
    try:
        done = _lease(owner, "acquire", serial, "--package", package, "--note", note,
                      "--ttl", f"{LEASE_TTL:.0f}", "--wait", f"{lease_wait():.0f}")  # fmt: skip
    except (OSError, subprocess.SubprocessError) as exc:
        raise Stop(LEASE_RED, f"the phone lease tool did not run ({exc!r}): nothing installed") from exc
    said = f"{done.stdout}{done.stderr}".strip()[-300:]
    if done.returncode == 3:  # noqa: PLR2004 - phone_lease: held elsewhere
        raise Stop(
            BUSY, f"{package} on the Pixel is leased by another session ({said}): the install runs later"
        )
    if done.returncode != 0:
        raise Stop(
            LEASE_RED, f"phone lease of {package} failed (exit {done.returncode}: {said}): nothing installed"
        )
    try:
        yield
    finally:
        with suppress(OSError, subprocess.SubprocessError):  # else its TTL and dead-owner check drop it
            _lease(owner, "release", serial, "--package", package)


def apksigner() -> str | None:
    """Find apksigner on PATH, else the newest under $ANDROID_HOME/build-tools (default the FOSS SDK)."""
    if found := shutil.which("apksigner"):
        return found
    home = Path(os.environ.get("ANDROID_HOME") or Path.home() / "sdk" / "foss-android-sdk")
    tools = sorted(
        home.glob("build-tools/*/apksigner"),
        key=lambda p: [int(x) for x in re.findall(r"\d+", p.parent.name)],
    )
    return str(tools[-1]) if tools else None


def digest(tool: str, apk: Path) -> str | None:
    """Return the SHA-256 of the APK's first signer certificate, None when apksigner cannot read one."""
    done = subprocess.run(  # noqa: S603 - fixed argv
        [tool, "verify", "--print-certs", str(apk)],
        capture_output=True,
        text=True,
        timeout=TOOL_TIMEOUT,
        check=False,
    )
    found = _DIGEST.search(done.stdout)
    return found.group(1).lower() if found else None


def _release_key() -> str:
    return os.environ.get("EXPECTED_SIGNER_SHA256", EXPECTED_SIGNER_DEFAULT).lower()


def check_signer(adb: Callable[..., subprocess.CompletedProcess[str]], apk: Path, package: str) -> Path:
    """Return the APK to install over the Pixel's `package` (`apk`, or its key-rotated copy); Stop if none."""
    tool = apksigner()
    if tool is None:
        why = "no apksigner on PATH or under $ANDROID_HOME/build-tools: the signer check cannot run, nothing "
        raise Stop(NO_SIGNER, f"{why}installed (build it: ~/src/foss-audit/scripts/foss_android_sdk.sh)")
    if (got := digest(tool, apk)) is None:
        raise Stop(
            SIGNER, f"apksigner could not read the signing certificate of {apk.name}: nothing installed"
        )
    paths = adb("shell", "pm", "path", package).stdout.replace("\r", "").splitlines()
    found = [line.removeprefix("package:") for line in paths if line.startswith("package:")]
    if not found:  # not on the Pixel: it must be kuhy's release key, or no later CI build installs over it
        want = _release_key()
        if want and got != want:
            raise Stop(SIGNER, f"{apk.name} is signed by {got[:16]}…, not kuhy's release key {want[:16]}…: "
                               "nothing installed")  # fmt: skip
        return apk
    base = next((path for path in found if path.endswith("/base.apk")), found[0])
    local = apk.parent / f"installed-{package}.apk"
    pulled = adb("pull", base, str(local), timeout=TOOL_TIMEOUT * 5)
    have = digest(tool, local) if pulled.returncode == 0 and local.is_file() else None
    local.unlink(missing_ok=True)
    if have is None:
        raise Stop(
            NO_SIGNER, f"could not read the signer of the Pixel's {package} ({base}): nothing installed"
        )
    if have == got:
        return apk
    rotated = apkrotate.rotated(tool, apk, have, got, _release_key())
    if rotated is not None and digest(tool, rotated) == got:
        return rotated  # the debug-signed app takes the release key in place, data kept
    why = f"{apk.name} is signed by {got[:16]}…, the Pixel's {package} by {have[:16]}…"
    raise Stop(SIGNER, f"{why}: adb install -r would be refused. The board never uninstalls: kuhy decides")
