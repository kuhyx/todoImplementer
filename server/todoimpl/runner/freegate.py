"""May a cheap turn use the free models? Public repo (`free-llm-check-dir`) and a gateway that answers.

Free providers log prompts, so a non-public repo never goes free; the server asks first so the
manager prompt never promises what the worker cannot do. Every failure is a plain "no": the manager then
does the work itself. Env: `TODOIMPL_FREE_GATEWAY` (default OmniRoute on 127.0.0.1:20128).
"""

from __future__ import annotations

import os
import re
import shutil
import urllib.error
import urllib.request
from pathlib import Path

GATEWAY = "http://127.0.0.1:20128"
PROBE_TIMEOUT = 2.0
_KEY_REL = Path(".config") / "omniroute" / "api_key"


def base_url() -> str:
    """Return the gateway's base URL: `$TODOIMPL_FREE_GATEWAY` or the local OmniRoute."""
    return os.environ.get("TODOIMPL_FREE_GATEWAY") or GATEWAY


def _gateway_error(key: str) -> tuple[str, bool] | None:
    """Probe the gateway; None when it answers, else (the exact error text, whether nothing answered)."""
    base = base_url()
    request = urllib.request.Request(  # noqa: S310 - loopback gateway URL
        f"{base}/v1/models", headers={"Authorization": f"Bearer {key}"}
    )
    try:
        with urllib.request.urlopen(request, timeout=PROBE_TIMEOUT):  # noqa: S310
            return None
    except urllib.error.HTTPError as exc:
        return f"gateway probe: HTTP {exc.code} from {base}/v1/models", False
    except OSError as exc:  # URLError, timeouts and refused connections are all OSErrors
        return f"gateway probe: {type(exc).__name__}: {exc}"[:500], True


def _key() -> str:
    try:
        return (Path.home() / _KEY_REL).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def has_pi() -> bool:
    """Say whether pi, the free harness, is installed with a node that runs it.

    `$TODOIMPL_PI`, `pi` on PATH, else the newest nvm install: the server's PATH has no nvm.
    """
    found = [os.environ.get("TODOIMPL_PI") or shutil.which("pi")]
    nvm = Path.home() / ".nvm" / "versions" / "node"
    found += [str(p) for p in sorted(nvm.glob("*/bin/pi"), key=_version, reverse=True)]
    for pi in filter(None, found):
        if not Path(pi).resolve().is_file():
            continue
        node = Path(pi).parent / "node"
        runner = str(node) if os.access(node, os.X_OK) else shutil.which("node")
        if runner:
            return True
    return False


def _version(path: Path) -> tuple[int, ...]:
    digits = re.findall(r"\d+", path.parts[-3])
    return tuple(int(d) for d in digits)


def harness() -> bool:
    """Say whether the free models have a harness: `$TODOIMPL_FREE_CLAUDE` (a test seam), else pi."""
    if os.environ.get("TODOIMPL_FREE_CLAUDE"):
        return True
    return not os.environ.get("TODOIMPL_FREE_NO_PI") and has_pi()


def check_gateway() -> bool:
    """Say whether the gateway answers with the key on disk (the `free` route's cached probe)."""
    return bool(key := _key()) and _gateway_error(key) is None
