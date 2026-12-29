"""The prompt's paragraph on kuhy's app store, for a card whose worktree holds one of his Android apps (DOCS-appstore.md).

kuhy, 2026-12-16 (part 91056a87-0): "todo implementer sessions can build and add the newest version of their app
for android in it, i would like something like my own personal play store with my apps". The store is the
`kuhyx/app-store` repo, checked out at `~/src/app-store`: `scripts/store.sh release <app dir> --detach` builds the
app's signed release APK and puts it on the shelf the phone's App Store app installs and updates from.

The paragraph is added only when the session can act on it: the store's checkout is there and the worktree holds a
Flutter app with an `android/` folder whose package is kuhy's own (the shelf refuses any other).

kuhy, 2026-12-29: "you install it, if you can't install figure out a way of installing it permanently for all future
sessions". A session had told him to install a build that was on his phone already, so the paragraph says who installs.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

# The packages the shelf accepts (app-store shelf/config.py PREFIXES).
PREFIXES = ("com.kuhy.", "dev.kuhy.", "com.kadonoakari")
_APP_ID = re.compile(r"""applicationId\s*=?\s*["']([\w.]+)["']""")


def store_script() -> Path:
    """Return the store's publish command (`$APP_STORE_SCRIPT` in tests)."""
    env = os.environ.get("APP_STORE_SCRIPT")
    return Path(env) if env else Path.home() / "src/app-store/scripts/store.sh"


def app_dir(cwd: Path) -> Path | None:
    """Return the Flutter Android app at `cwd`, `cwd/app` or one level below (as `store.sh release` finds it)."""
    try:
        below = sorted(p for p in cwd.iterdir() if p.is_dir() and not p.name.startswith("."))
    except OSError:
        return None
    for cand in (cwd, cwd / "app", *below, *(p / "app" for p in below)):
        if (cand / "pubspec.yaml").is_file() and (cand / "android/app").is_dir():
            return cand
    return None


def package_of(app: Path) -> str | None:
    """Return the app's applicationId from its Gradle file, else None."""
    for name in ("build.gradle.kts", "build.gradle"):
        try:
            match = _APP_ID.search((app / "android/app" / name).read_text(encoding="utf-8"))
        except OSError:
            continue
        if match:
            return match.group(1)
    return None


def hint(cwd: Path) -> str | None:
    """Return the prompt's app store paragraph for a session working in `cwd`, or None when it has no such app."""
    script = store_script()
    app = app_dir(cwd)
    if app is None or not script.is_file():
        return None
    package = package_of(app)
    if package is None or not package.startswith(PREFIXES):
        return None
    return (
        f"kuhy's app store: this repo's Android app ({package}) goes on his personal store, which his phone "
        "installs and updates from. Once a change to the app is committed and pushed, put its newest build there:\n"
        f"{script} release {app} --detach\n"
        "It builds the signed release APK in the background and prints its log; follow the log until the unit ends. "
        "'on the shelf' means the build is in the store, and the last line says what his phone runs. The phone "
        "installs an update by itself: never tell him to install or update an app. If he wants an app that his phone "
        f"lacks, you install it: {script} install {package}\n"
        "A refusal names its reason (key, package or versionCode). Skip it when nothing in the app changed."
    )
