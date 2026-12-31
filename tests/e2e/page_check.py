#!/usr/bin/python3
"""Live check of the PC page: the built Flutter page of a sandbox server, in a headless Chromium.

    page_check.py <sandbox url> <output dir>

Start the server with `sandbox.py up`, `sandbox.py limit on` and `sandbox.py serve`; build the page first
(`make web-build`). It draws every page at a PC, a wide PC and a phone size, then adds a task the way kuhy does:
types it, pastes a picture, presses Ctrl+Enter. Screenshots go to <output dir>; exit 1 names what failed.
Needs the system Python (`websocket`) and Chromium. Never point it at kuhy's own server: it adds a task.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from cdp_driver import Cdp, goto, launch, page_ws

SIZES = {"pc": (1440, 900), "wide": (1920, 1080), "phone": (412, 915)}
PAGES = ("/", "/sessions", "/usage", "/archive", "/issues", "/gateway")
TITLE = f"page check {int(time.time())}"
REAL_PORT = ":8786"
REPO = "e2e-demo"  # the sandbox's public repo

# Flutter draws on a canvas; its accessibility tree is what a script can find things by.
SEMANTICS = "document.querySelector('flt-semantics-placeholder')?.click()"
FIND = """(() => {
  for (const el of document.querySelectorAll('flt-semantics-host *')) {
    const said = el.getAttribute('aria-label') ?? el.childNodes[0]?.nodeValue ?? el.textContent;
    if (said !== %s && el.tagName !== %s) continue;
    const b = el.getBoundingClientRect();
    return [(b.left + b.right) / 2, (b.top + b.bottom) / 2];
  }
  return null;
})()"""
PASTE = """(async () => {
  const canvas = Object.assign(document.createElement('canvas'), {width: 40, height: 30});
  canvas.getContext('2d').fillRect(0, 0, 40, 30);
  const blob = await new Promise((done) => canvas.toBlob(done, 'image/png'));
  const data = new DataTransfer();
  data.items.add(new File([blob], 'shot.png', {type: 'image/png'}));
  const event = new ClipboardEvent('paste', {bubbles: true, cancelable: true, clipboardData: data});
  (document.activeElement ?? document.body).dispatchEvent(event);
  return event.defaultPrevented;
})()"""


def click(cdp: Cdp, label: str | None, tag: str = "") -> None:
    """Click the first thing said as `label` (or of the element `tag`)."""
    at = cdp.js(FIND % (json.dumps(label), json.dumps(tag)))
    if at is None:
        raise SystemExit(f"nothing on the page says {label or tag!r}")
    for kind in ("mousePressed", "mouseReleased"):
        cdp.call("Input.dispatchMouseEvent", type=kind, x=at[0], y=at[1], button="left", clickCount=1)
    time.sleep(1)


def add_task(cdp: Cdp, base: str, out: Path) -> list[str]:
    """Add a task with a pasted picture through the page; name what went wrong."""
    goto(cdp, base + "/", 5)
    cdp.js(SEMANTICS)
    time.sleep(1)
    click(cdp, "new\nAdd")  # tooltip and glyph name of the header's button
    click(cdp, REPO)
    click(cdp, None, "TEXTAREA")
    cdp.call("Input.insertText", text=f"{TITLE}\nfrom the page")
    wrong = [] if cdp.js(PASTE) else ["the page did not take the pasted picture"]
    time.sleep(1.5)
    cdp.shot(out / "add-task.png")
    # The Ctrl key itself too: Flutter asks which keys are down, not the event's modifier flag.
    for kind, key, code, down in (
        ("rawKeyDown", "Control", 17, 2),
        ("rawKeyDown", "Enter", 13, 2),
        ("keyUp", "Enter", 13, 2),
        ("keyUp", "Control", 17, 0),
    ):
        name = "ControlLeft" if key == "Control" else key
        cdp.call(
            "Input.dispatchKeyEvent", type=kind, key=key, code=name, windowsVirtualKeyCode=code, modifiers=down
        )
    for _ in range(20):
        time.sleep(0.5)
        with urllib.request.urlopen(f"{base}/api/board", timeout=5) as answer:
            board = answer.read().decode()
        if TITLE in board:
            break
    else:
        wrong.append("Ctrl+Enter added no task")
    cdp.shot(out / "added-task.png")
    return wrong


def main() -> int:
    """Draw every page, then add a task; return the exit code."""
    if len(sys.argv) != 3 or REAL_PORT in sys.argv[1]:
        print(__doc__)
        return 2
    base, out = sys.argv[1].rstrip("/"), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    wrong = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        chromium = launch(*SIZES["pc"], profile)
        try:
            cdp = Cdp(page_ws())
            for domain in ("Page", "Runtime", "Log"):
                cdp.call(f"{domain}.enable")
            for name, size in SIZES.items():
                cdp.set_viewport(*size, mobile=name == "phone")
                for path in PAGES:
                    goto(cdp, "about:blank", 0.2)
                    goto(cdp, base + path, 4)
                    cdp.shot(out / f"{name}-{path.strip('/') or 'board'}.png")
            # A sandbox has no usage store, gateway or log: those answers are not the page's fault.
            wrong += [e for e in cdp.errors if "Failed to load resource" not in e]
            cdp.set_viewport(*SIZES["pc"], mobile=False)
            wrong += add_task(cdp, base, out)
        finally:
            chromium.kill()
            chromium.wait()
    print("\n".join(wrong) or f"ok: screenshots in {out}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
