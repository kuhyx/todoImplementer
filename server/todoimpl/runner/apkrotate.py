"""A CI release over a debug-signed app on the Pixel: rotate its key in place, never uninstall (T2686).

kuhy, 2026-12-07: "make the phone resilient to losing data when the app gets uninstalled". The workout app
(card d3142f69-0) was on the Pixel signed with this PC's debug key (`~/.android/debug.keystore`, from a local
build), while CI signs its releases with kuhy's release key, so `adb install -r` would be refused and the
only other way, an uninstall, wipes the app's data (and the focus owner blocks it for enforcement apps).
Android's key rotation (APK Signature Scheme v3) is the way through: a lineage, signed by both keys, says
the release key succeeds the debug key, and an APK signed with that lineage installs over the debug-signed
app as an ordinary `install -r`, data kept, its signer the release key from then on. Every later CI build
then installs with no rotation.

`rotated()` does it only for that one pair: the Pixel's app signed by this PC's debug key and the CI APK by
kuhy's release key (`apkguard.EXPECTED_SIGNER_SHA256`). The lineage is per key pair, so one file serves every
app (`~/.android/release/debug-to-release.lineage`, made once with `apksigner rotate`); the release key's
passwords come from `~/.android/release/key.properties` (phone_deploy's) and reach apksigner as env, never
argv. Anything else (another key, no keystore, no key.properties) returns None: apkguard reports the
mismatch to kuhy as before.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

MIN_SDK = "28"  # v3 key rotation: Android 9+, the Pixel runs 16
TIMEOUT = 300.0
_FINGERPRINT = re.compile(r"SHA256:\s*([0-9A-F:]{95})")


def _android() -> Path:
    return Path(os.environ.get("TODOIMPL_ANDROID_DIR") or Path.home() / ".android")


def debug_keystore() -> Path:
    """Return this PC's debug keystore, the one a local `flutter build` signs with."""
    return _android() / "debug.keystore"


def debug_digest() -> str | None:
    """SHA-256 of the debug key's certificate (`TODOIMPL_DEBUG_SIGNER_SHA256` for tests), None if none."""
    if own := os.environ.get("TODOIMPL_DEBUG_SIGNER_SHA256"):
        return own.lower()
    if not debug_keystore().is_file():
        return None
    try:
        done = subprocess.run(  # noqa: S603 - fixed argv
            ["keytool", "-list", "-v", "-keystore", str(debug_keystore()), "-storepass", "android"],  # noqa: S607
            capture_output=True, text=True, timeout=60, check=False,
        )  # fmt: skip
    except OSError, subprocess.SubprocessError:
        return None
    found = _FINGERPRINT.search(done.stdout)
    return found.group(1).replace(":", "").lower() if found else None


def _release_props() -> dict[str, str] | None:
    path = _android() / "release" / "key.properties"
    if not path.is_file():
        return None
    props = dict(line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines() if "=" in line)
    need = ("storeFile", "storePassword", "keyAlias", "keyPassword")
    return props if all(props.get(key) for key in need) and Path(props["storeFile"]).is_file() else None


def lineage() -> Path:
    """Return the debug -> release lineage file, shared by every app."""
    return _android() / "release" / "debug-to-release.lineage"


def rotated(tool: str, apk: Path, have: str, got: str, release: str) -> Path | None:
    """Return `apk` re-signed with the debug -> release lineage, or None when that is not the case at hand.

    `have` is the Pixel's app's signer, `got` the APK's, `release` kuhy's release key.
    """
    props = _release_props()
    if got != release or have != debug_digest() or props is None or not debug_keystore().is_file():
        return None
    env = {
        **os.environ,
        "TODOIMPL_KS_PASS": props["storePassword"],
        "TODOIMPL_KEY_PASS": props["keyPassword"],
    }
    old = ["--ks", str(debug_keystore()), "--ks-key-alias", "androiddebugkey",
           "--ks-pass", "pass:android", "--key-pass", "pass:android"]  # fmt: skip
    new = ["--ks", props["storeFile"], "--ks-key-alias", props["keyAlias"],
           "--ks-pass", "env:TODOIMPL_KS_PASS", "--key-pass", "env:TODOIMPL_KEY_PASS"]  # fmt: skip

    def run(*args: str) -> bool:
        try:
            done = subprocess.run(  # noqa: S603 - fixed argv, passwords in env
                [tool, *args], capture_output=True, text=True, timeout=TIMEOUT, env=env, check=False
            )
        except OSError, subprocess.SubprocessError:
            return False
        return done.returncode == 0

    if not lineage().is_file() and not run("rotate", "--out", str(lineage()), "--old-signer", *old,
                                           "--new-signer", *new):  # fmt: skip
        return None
    out = apk.with_name(f"{apk.stem}-rotated.apk")
    signed = run("sign", "--in", str(apk), "--out", str(out), *old, "--next-signer", *new,
                 "--lineage", str(lineage()), "--rotation-min-sdk-version", MIN_SDK)  # fmt: skip
    return out if signed and out.is_file() else None
