"""scripts/pair_link.sh against a real server: its link pairs a laptop's browser; no board is an error."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from httpfakes import Live
from phonehttpfakes import PUBLIC, public, token_of

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "pair_link.sh"
LAPTOP = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/150.0.0.0 Safari/537.36"


def _run(port: int) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT)],
        capture_output=True,
        text=True,
        env={**os.environ, "TODOIMPL_APP_PORT": str(port)},
        timeout=30,
        check=False,
    )


def test_the_link_pairs_a_laptop_browser_once(live: Live) -> None:
    done = _run(live.port)
    assert done.returncode == 0, done.stderr
    link = urlsplit(done.stdout.strip())
    assert (link.scheme, link.netloc, link.path) == ("https", PUBLIC, "/pair")
    assert public(live, "GET", "/").status == 401
    paired = public(live, "GET", f"/pair?{link.query}", **{"User-Agent": LAPTOP})
    assert paired.status == 303
    assert public(live, "GET", "/", token_of(paired)).status == 200
    assert public(live, "GET", f"/pair?{link.query}", **{"User-Agent": LAPTOP}).status == 403


def test_no_board_here_is_a_clear_error() -> None:
    done = _run(1)
    assert done.returncode == 1
    assert "run this on the PC that runs it" in done.stderr
    assert done.stdout == ""
