#!/usr/bin/python3
"""Live check that the browser's address names what the PC page shows, in a headless Chromium.

    address_check.py <sandbox url> <output dir>

Same server and needs as page_check.py; it only opens and closes things. It opens a card (the address gets
`#task=<id>`), reloads (still open), goes Back (closed) and Forward (open), turns to /usage and back, and
asks for a card that is not there (the page says so). Exit 1 names what failed.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from cdp_driver import Cdp, goto, launch, page_ws
from page_check import SEMANTICS, SIZES, click

SAID = """[...document.querySelectorAll('flt-semantics-host *')]
  .map((el) => el.getAttribute('aria-label') ?? el.childNodes[0]?.nodeValue ?? '').join('\\n')"""


class Page:
    """The page, and what it did wrong so far."""

    def __init__(self, cdp: Cdp, base: str, out: Path) -> None:
        """Drive the page of the server at base through cdp."""
        self.cdp, self.base, self.out = cdp, base, out
        self.wrong: list[str] = []

    def said(self) -> str:
        """Return every text of the accessibility tree."""
        self.cdp.js(SEMANTICS)
        time.sleep(1)
        return str(self.cdp.js(SAID))

    def expect(self, step: str, address: str, text: str = "", *, gone: str = "") -> None:
        """Note a step whose address or text is not the one it should be."""
        time.sleep(1.5)
        now, said = str(self.cdp.js("location.pathname + location.hash")), self.said()
        self.cdp.shot(self.out / f"{step.replace(' ', '-')}.png")
        if now != address:
            self.wrong.append(f"{step}: the address is {now}, not {address}")
        if text not in said:
            self.wrong.append(f"{step}: the page does not say {text!r}")
        if gone and gone in said:
            self.wrong.append(f"{step}: the page still says {gone!r}")


def check(page: Page, card: dict[str, str]) -> None:
    """Walk through the steps; `inside` is said only by an open card's sheet."""
    cdp, link, inside = page.cdp, f"/#task={card['id']}", card["inside"]
    goto(cdp, page.base + "/", 5)
    page.expect("start", "/", card["title"], gone=inside)
    for step, script, address, open_ in (
        ("typed hash", f"location.hash = 'task={card['id']}'", link, True),
        ("reload", "location.reload()", link, True),
        ("back", "history.back()", "/", False),
        ("forward", "history.forward()", link, True),
        ("back again", "history.back()", "/", False),
    ):
        cdp.js(script)
        time.sleep(4 if step == "reload" else 0)
        page.expect(step, address, inside if open_ else "", gone="" if open_ else inside)
    click(cdp, "Usage")
    page.expect("usage tab", "/usage")
    cdp.js("history.back()")
    page.expect("back from usage", "/", card["title"])
    goto(cdp, "about:blank", 0.2)
    goto(cdp, f"{page.base}/#task=no-such-card", 5)
    page.expect("dead link", "/#task=no-such-card", "no card no-such-card on this board")


def main() -> int:
    """Run the steps on the sandbox's first card; return the exit code."""
    if len(sys.argv) != 3 or ":8786" in sys.argv[1]:
        print(__doc__)
        return 2
    base, out = sys.argv[1].rstrip("/"), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(f"{base}/api/board", timeout=5) as answer:
        card = next(t for t in json.load(answer)["tasks"] if t["column"] == "backlog")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        chromium = launch(*SIZES["wide"], profile)
        try:
            cdp = Cdp(page_ws())
            for domain in ("Page", "Runtime", "Log"):
                cdp.call(f"{domain}.enable")
            cdp.set_viewport(*SIZES["wide"], mobile=False)
            page = Page(cdp, base, out)
            check(page, {**card, "inside": "Won't do"})
            page.wrong += [e for e in cdp.errors if "Failed to load resource" not in e]
        finally:
            chromium.kill()
            chromium.wait()
    print("\n".join(page.wrong) or f"ok: screenshots in {out}")
    return 1 if page.wrong else 0


if __name__ == "__main__":
    sys.exit(main())
